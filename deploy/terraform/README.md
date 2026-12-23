# Skeleton Terraform PDP-Guard

Status: skeleton, belum teruji apply. Direktori ini tidak memasang
resource cloud apa pun. Ia hanya mendefinisikan variabel, topologi yang
direncanakan, dan output kontrak agar operator dapat menambahkan modul
provider pilihannya sendiri tanpa mengikat PDP-Guard ke satu cloud.

Meng-apply skeleton ini hanya membuat record `terraform_data` di state.
Gateway, PostgreSQL, Redis, jaringan, dan secret belum dibuat oleh
skeleton ini.

## Isi

- `main.tf`: versi Terraform minimum, catatan backend, dan topologi rencana.
- `variables.tf`: variabel non-secret dan penanda variabel sensitif tanpa
  nilai default yang di-hardcode.
- `outputs.tf`: awalan nama, tag, topologi rencana, endpoint yang masih
  null, dan daftar nama secret yang harus dibuat operator.

## Region Indonesia dan BYOC

Pilih region sesuai provider dan kebijakan data operator, lalu verifikasi
ketersediaan layanan, kuota, dan syarat kontraknya sendiri. Contoh nama
region di Indonesia yang umum dipakai sebagai titik awal pemeriksaan:

- AWS Asia Pacific (Jakarta): `ap-southeast-3`
- Google Cloud Jakarta: `asia-southeast2`
- Azure Indonesia Central: `indonesiacentral`

Mode `byoc` berarti infrastruktur berjalan di akun cloud atau jaringan
operator sendiri, termasuk VPC, database, Redis, registry image, dan
secret manager milik operator. Mode `managed` berarti layanan terkelola
tetap di akun operator. Skeleton ini tidak menentukan pilihan hukum atau
lokasi pemrosesan data. Keputusan itu milik operator bersama penasihatnya.

## Cara operator melengkapinya

1. Aktifkan backend state remote terenkripsi dengan versioning, penguncian
   state, dan akses terbatas. State dapat memuat nilai sensitif.
2. Tambahkan provider dan modul operator untuk jaringan privat, gateway
   (Kubernetes atau VM), PostgreSQL, Redis, ingress TLS, dan secret manager.
   PostgreSQL dan Redis tidak boleh terekspos publik.
3. Isi secret hanya lewat secret manager, variabel CI terlindung, atau
   `TF_VAR_` dari shell operator. Jangan menulis secret di file `.tf`,
   `.tfvars`, atau output.
4. Hubungkan endpoint hasil modul ke `gateway_endpoint`,
   `postgres_endpoint`, dan `redis_endpoint` di `outputs.tf`.
5. Jalankan `terraform fmt`, `terraform validate`, dan `terraform plan`
   di lingkungan staging, baca plan baris demi baris, lalu uji apply dan
   destroy di akun non-produksi sebelum menyentuh produksi.

Contoh variabel non-secret:

```hcl
environment      = "staging"
deployment_mode  = "byoc"
region           = "ap-southeast-3"
gateway_image    = "registry.contoh.internal/pdp-guard:0.1.0"
ingress_hostname = "gateway.contoh.internal"
```

File variabel yang memuat nilai khusus lingkungan sebaiknya tidak masuk
git kecuali isinya benar-benar non-secret dan sudah ditinjau.
