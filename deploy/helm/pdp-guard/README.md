# Chart Helm PDP-Guard

Chart ini memasang gateway PDP-Guard saja. PostgreSQL dan Redis tidak
dipasang di dalam cluster oleh chart ini. Keduanya layanan eksternal
opsional, misalnya layanan managed di region Indonesia atau instalasi
BYOC di jaringan operator, dan dihubungkan lewat `DATABASE_URL` serta
`REDIS_URL` dari Secret.

## Prasyarat

- Kubernetes 1.27 atau lebih baru dan Helm 3.
- Image gateway yang sudah dibangun operator dari `deploy/docker/Dockerfile`
  dan didorong ke registry operator.
- Secret yang dibuat operator dari secret manager. Kunci yang diharapkan:
  `PDP_API_KEY_HASH`, `PDP_API_KEY_PEPPER`, `PDP_UPSTREAM_API_KEY`,
  `PDP_AUDIT_SIGNING_KEY`, serta `DATABASE_URL` dan `REDIS_URL` bila
  layanan eksternal dipakai dan versi gateway mendukungnya.

Jangan menulis secret asli di `values.yaml`, file values turunan, atau git.
Template `secret-example.yaml` hanya menunjukkan bentuk kunci dan mati
secara default.

## Pasang

```bash
helm upgrade --install pdp-guard deploy/helm/pdp-guard \
  --namespace pdp-guard --create-namespace \
  --set image.repository=registry.contoh.internal/pdp-guard \
  --set image.tag=0.1.0 \
  --set secret.existingSecret=pdp-guard-secret
```

Aktifkan layanan eksternal dan ingress lewat file values operator yang
tidak memuat secret:

```yaml
externalPostgres:
  enabled: true
  host: postgres.contoh.internal
  port: 5432
  database: pdp_guard
  sslMode: require
externalRedis:
  enabled: true
  host: redis.contoh.internal
  port: 6379
  tls: true
ingress:
  enabled: true
networkPolicy:
  ingressFromNamespaces:
    - ingress-nginx
  egressCIDRs:
    - 10.20.0.0/24
```

## Keamanan pod

Pod berjalan non-root dengan UID dan GID 10001, root filesystem hanya
baca, direktori `/tmp` dari emptyDir terbatas, semua capability Linux
dibuang, privilege escalation dimatikan, seccomp `RuntimeDefault`, dan
token service account tidak dipasang otomatis. Probe liveness memakai
`/health/live` dan probe readiness memakai `/health/ready`.

NetworkPolicy default membatasi ingress ke port 8000 dan egress ke DNS
serta port 443, 5432, dan 6379. Tanpa `networkPolicy.egressCIDRs`,
tujuan egress belum dibatasi per alamat. Isi CIDR layanan eksternal
atau arahkan egress lewat proxy operator sebelum produksi, dan sesuaikan
label pod DNS bila cluster tidak memakai label `k8s-app: kube-dns`.

## Verifikasi sebelum produksi

Jalankan `helm lint deploy/helm/pdp-guard` dan
`helm template pdp-guard deploy/helm/pdp-guard` di lingkungan operator,
periksa hasil render tidak memuat secret asli, lalu uji probe, ingress
TLS, batas body 1 MB, streaming tanpa buffering, dan koneksi ke
PostgreSQL serta Redis eksternal di cluster staging.
