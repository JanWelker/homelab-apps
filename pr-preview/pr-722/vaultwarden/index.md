# Vaultwarden

[Vaultwarden](<https://github.com/dani-garcia/vaultwarden>) is the household password manager: a server for the official Bitwarden browser, desktop and mobile clients. Upstream publishes an image and no chart, so `vaultwarden/` is plain manifests around the official image, per [Conventions → Official upstream sources only](<https://homelab-apps.wlkr.ch/conventions/index.md#2-official-upstream-sources-only>).

## At a glance

|  |  |
| --- | --- |
| URL | [vaultwarden.infra.k8s.wlkr.ch](<https://vaultwarden.infra.k8s.wlkr.ch>), LAN and VPN only |
| Authentication | Authentik OIDC for the account, the master password for the vault |
| Storage | A PVC for attachments, Sends and the session signing key |
| Database | CloudNativePG `Cluster` `vaultwarden-db` |
| Secrets | `kv/vaultwarden/oidc` in OpenBao |
| Files | [`vaultwarden/`](<https://github.com/JanWelker/homelab-apps/tree/main/vaultwarden>) |

## Configuration

| Setting | Why |
| --- | --- |
| `infra-gateway`, not `apps-gateway` | A password store has no reason to face the Internet; the clients keep an encrypted copy and work offline between syncs. The platform admits the namespace to that listener |
| The `-alpine` image | Same release, same project; the Debian variant carries a MariaDB client with fixable criticals that the [image gate](<https://homelab.wlkr.ch/development/maintenance/#ci-workflows>) refuses |
| The namespace enforces `restricted` | The image runs as any uid once `ROCKET_PORT` is above 1024, writes only `/data` and `/tmp`, and needs no capability |
| One replica, `Recreate` | The data volume is `ReadWriteOnce` |
| `DATABASE_URL` from `vaultwarden-db-app`, key `uri` | See [the contract](<https://homelab.wlkr.ch/platform/cloudnative-pg/#the-contract>) |
| `SSO_ONLY`, `SIGNUPS_ALLOWED=false` | Authentik decides who has an account; see [OIDC](<#oidc>) |
| `ORG_CREATION_USERS=none` | The default lets every user create an organization and invite any address into it. To create one, set your own address here for as long as it takes, then set it back; existing organizations are unaffected. The value is in a public manifest, which is why no address stays in it |
| `ORG_EVENTS_ENABLED`, `EVENTS_DAYS_RETAIN` | An organization's event log, off by default, records who read, changed or shared an item of a shared vault; without a retention the cleanup job never runs |
| No `ADMIN_TOKEN` | The admin page stays off: nothing it configures is needed, and it is the one page that would hold a server-wide credential |
| `DISABLE_ICON_DOWNLOAD`, `ICON_CACHE_TTL=0` | No website icons: fetching them dials every site in the vault. No push relay either, which would go through Bitwarden's servers |
| `IP_HEADER`, the pod CIDR in `IP_HEADER_TRUSTED_PROXIES` | The login rate limits count the client, not Cilium's Envoy; see [Behind the Gateway](<https://homelab-apps.wlkr.ch/conventions/index.md#behind-the-gateway>) |

### OIDC

The provider, the `vaultwarden-users` group and its binding live in the platform's `blueprints-workloads.yaml` ([Authentik → Adding an application](<https://homelab.wlkr.ch/platform/authentik/#adding-an-application>)). Vaultwarden keys an account on the token's `iss` and `sub`, not the email.

| Setting | Why |
| --- | --- |
| `SSO_AUTHORITY` ends in `/` | It must equal the `issuer` Authentik publishes, trailing slash included |
| `offline_access` in `SSO_SCOPES` | Without a refresh token the clients are logged out when the access token expires |
| The `vaultwarden` scope | Authentik's stock `email` mapping sends `email_verified: false`, and Vaultwarden refuses an SSO sign-up on that. This mapping sets it true; claims merge in scope-name order, so it wins. It is safe because users cannot change their own email in Authentik |
| `SSO_SIGNUPS_MATCH_EMAIL=false` | An SSO login never attaches to an existing account by email alone |

The master password still encrypts the vault and is not Authentik's: nobody can reset it, and a forgotten one loses that vault.

Authentik decides who may log in, not who stays logged in:

| Path | What Authentik controls |
| --- | --- |
| A new login | Everything: the group binding and the second factor are checked |
| A logged-in client | Nothing until the user is deactivated. Authentik checks the group only at login; the refresh token is long-lived, is renewed at every use and outlives the Authentik session |
| A personal API key, under **Settings → Security → Keys** | Nothing. `SSO_ONLY` does not cover the key's login, which also skips the second factor; it returns the vault still encrypted |

Hence the steps in [Removing a person](<#removing-a-person>).

### Storage

The vault items are in the database: WAL and nightly base backups to its prefix of `offsite`, per [Conventions → PostgreSQL](<https://homelab-apps.wlkr.ch/conventions/index.md#3-postgresql-is-always-a-cloudnativepg-cluster>). The PVC holds attachments, Sends and `rsa_key.pem`; a PVC's backup is in [What you do not have to write](<https://homelab-apps.wlkr.ch/conventions/index.md#what-you-do-not-have-to-write>). Losing the key only logs every client out; a copy of it in the wrong hands, together with the database, signs a session for any account.

The database backups are not encrypted in the bucket ([why](<https://homelab.wlkr.ch/platform/cloudnative-pg/#backups>)). Each vault in them is, under its master password, so that password is what stands between a leaked backup and the logins: see [Usage](<#usage>).

### Secrets

| Path | Keys | Written by |
| --- | --- | --- |
| `kv/vaultwarden/oidc` | `client-secret` | The `PushSecret` in `secrets.yaml`, once; Authentik reads it through its own `ExternalSecret` |

The client ID is `vaultwarden`, in clear on both sides.

### Network policy

The rules in `vaultwarden/networkpolicy.yaml`. The shape is [Conventions → Ship a `CiliumNetworkPolicy`](<https://homelab-apps.wlkr.ch/conventions/index.md#5-ship-a-ciliumnetworkpolicy>).

| Rule | Why |
| --- | --- |
| Namespace peers and host probes | [Shared rules](<https://homelab.wlkr.ch/platform/security-policies/#what-every-policy-contains>) preserve database access |
| Gateway on the app's port; deny local pod callers | Protect forwarded IPs, including live sync |
| Ingress from Prometheus on the exporter's port, `GET /metrics` only | The database's metrics; Vaultwarden exposes none |
| Ingress from `cnpg-system` on the instance manager's status port | [Sync stuck on the database](<https://homelab-apps.wlkr.ch/conventions/index.md#sync-stuck-on-the-database>) |
| Egress from the server to the Authentik server pods and to `auth.k8s.wlkr.ch` on 443 | Discovery, keys and the token endpoint; both halves for the reason in [OpenCloud → Network policy](<https://homelab-apps.wlkr.ch/opencloud/index.md#network-policy>) |
| Egress from the database's pods to `kube-apiserver` | [Sync stuck on the database](<https://homelab-apps.wlkr.ch/conventions/index.md#sync-stuck-on-the-database>) |

## Usage

1. Add the person to `vaultwarden-users` in Authentik. Membership lets them log in and create their account.
2. In a Bitwarden client, set the server to `https://vaultwarden.infra.k8s.wlkr.ch` under **Self-hosted**, choose single sign-on, and log in at Authentik.
3. Choose a master password on the first login: a long passphrase used nowhere else, since it alone protects the vault in every backup.
4. Turn off **Settings → Appearance → Show website icons** in each client. The server fetches no icons, so the clients only ask it in vain, once per vault entry.

### Removing a person

Taking them out of `vaultwarden-users` stops the next login and nothing else; see the table in [OIDC](<#oidc>).

1. Deactivate the user in Authentik. That deletes their tokens, and their clients stop syncing when the current access token expires, within the hour.
2. Remove them from every organization, under **Members**.
3. Disable the account and end its sessions. The admin page is off, so this is what its **Disable** button does, by hand:

   ```bash
   kubectl -n vaultwarden exec -it vaultwarden-db-1 -c postgres -- psql vaultwarden
   ```

   ```sql
   BEGIN;
   UPDATE users SET enabled = false, security_stamp = gen_random_uuid()::text
     WHERE email = '<address>';
   DELETE FROM devices
     WHERE user_uuid = (SELECT uuid FROM users WHERE email = '<address>');
   COMMIT;
   ```

   A disabled account's API key is refused too.

## Health check

```bash
kubectl -n vaultwarden get pods,pvc,cluster,externalsecret,pushsecret
curl -s https://vaultwarden.infra.k8s.wlkr.ch/alive
```

The pod is `Running`, the `Cluster` is healthy, the `PushSecret` and the `ExternalSecret` are `Ready`, and `/alive` prints a timestamp.

## Pitfalls

- **`Failed to discover OpenID provider` in the log.** `SSO_AUTHORITY` lacks the trailing `/`, or the egress rules to Authentik are missing.
- **Authentik logs the user in, Vaultwarden refuses the sign-up as unverified.** The `vaultwarden` scope is missing from `SSO_SCOPES` or from the provider's mappings.
- **Authentik answers "Permission denied".** The user is not in `vaultwarden-users`.
- **A new device cannot log in, logged-in ones still unlock.** Authentik is down; unlocking uses only the master password.
