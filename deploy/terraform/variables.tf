# Variabel skeleton Terraform PDP-Guard.
# Tidak ada secret yang di-hardcode di file ini. Variabel sensitif tidak
# punya nilai default dan harus diisi dari secret manager operator.

variable "project_name" {
  description = "Nama proyek untuk penamaan resource dan tag."
  type        = string
  default     = "pdp-guard"

  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9-]*$", var.project_name))
    error_message = "project_name hanya boleh huruf kecil, angka, dan tanda hubung."
  }
}

variable "environment" {
  description = "Nama lingkungan, misalnya staging atau production."
  type        = string
  default     = "staging"

  validation {
    condition     = contains(["dev", "staging", "production"], var.environment)
    error_message = "environment harus dev, staging, atau production."
  }
}

variable "deployment_mode" {
  description = "byoc berarti infrastruktur di akun atau jaringan operator sendiri. managed berarti layanan cloud terkelola di akun operator."
  type        = string
  default     = "byoc"

  validation {
    condition     = contains(["byoc", "managed"], var.deployment_mode)
    error_message = "deployment_mode harus byoc atau managed."
  }
}

variable "region" {
  description = "Region provider pilihan operator. Contoh region Indonesia: ap-southeast-3 (AWS Jakarta), asia-southeast2 (Google Cloud Jakarta), indonesiacentral (Azure Indonesia Central). Ketersediaan layanan per region wajib diverifikasi operator."
  type        = string
  default     = "ap-southeast-3"
}

variable "gateway_image" {
  description = "Image gateway lengkap dengan tag atau digest dari registry operator."
  type        = string
  default     = "registry.contoh.internal/pdp-guard:0.1.0"
}

variable "gateway_replicas" {
  description = "Jumlah replika gateway yang direncanakan."
  type        = number
  default     = 2

  validation {
    condition     = var.gateway_replicas >= 1
    error_message = "gateway_replicas minimal 1."
  }
}

variable "gateway_cpu" {
  description = "CPU per replika gateway dalam satuan vCPU pecahan, misalnya 0.5."
  type        = number
  default     = 0.5
}

variable "gateway_memory_mb" {
  description = "Memori per replika gateway dalam MB."
  type        = number
  default     = 512
}

variable "ingress_hostname" {
  description = "Hostname ingress gateway. Sertifikat TLS dipasang operator."
  type        = string
  default     = "gateway.contoh.internal"
}

variable "allowed_ingress_cidrs" {
  description = "CIDR yang boleh mengakses ingress. Jangan membuka 0.0.0.0/0 tanpa keputusan risiko tertulis."
  type        = list(string)
  default     = []
}

variable "egress_mode" {
  description = "Mode egress ke provider upstream: direct, proxy, atau nat. Pilihan akhir mengikuti kebijakan jaringan operator."
  type        = string
  default     = "proxy"

  validation {
    condition     = contains(["direct", "proxy", "nat"], var.egress_mode)
    error_message = "egress_mode harus direct, proxy, atau nat."
  }
}

variable "postgres_enabled" {
  description = "Rencanakan PostgreSQL eksternal untuk audit, tenant, dan policy."
  type        = bool
  default     = true
}

variable "postgres_engine_version" {
  description = "Versi PostgreSQL yang direncanakan."
  type        = string
  default     = "16"
}

variable "postgres_instance_class" {
  description = "Kelas instance PostgreSQL menurut provider operator."
  type        = string
  default     = "kecil"
}

variable "postgres_storage_gb" {
  description = "Penyimpanan PostgreSQL dalam GB."
  type        = number
  default     = 20
}

variable "postgres_multi_az" {
  description = "Aktifkan standby multi zona bila provider dan anggaran mendukung."
  type        = bool
  default     = false
}

variable "postgres_backup_retention_days" {
  description = "Retensi backup otomatis PostgreSQL dalam hari."
  type        = number
  default     = 7
}

variable "redis_enabled" {
  description = "Rencanakan Redis eksternal untuk vault tokenisasi TTL pendek dan rate limit terdistribusi."
  type        = bool
  default     = true
}

variable "redis_engine_version" {
  description = "Versi Redis yang direncanakan."
  type        = string
  default     = "7"
}

variable "redis_node_type" {
  description = "Tipe node Redis menurut provider operator."
  type        = string
  default     = "kecil"
}

variable "tags" {
  description = "Tag tambahan non-secret untuk resource operator."
  type        = map(string)
  default     = {}
}

# Variabel sensitif berikut hanya penanda kontrak untuk modul operator.
# Skeleton ini tidak memakainya untuk membuat resource dan tidak
# menampilkannya di output. Isi lewat TF_VAR_ atau secret manager,
# jangan lewat file yang masuk git.
variable "postgres_admin_password" {
  description = "Kata sandi admin PostgreSQL dari secret manager operator."
  type        = string
  sensitive   = true
  default     = null
}

variable "redis_auth_token" {
  description = "Token autentikasi Redis dari secret manager operator."
  type        = string
  sensitive   = true
  default     = null
}
