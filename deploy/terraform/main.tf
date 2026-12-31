# Skeleton Terraform PDP-Guard yang provider-agnostic sebisa mungkin.
#
# STATUS: skeleton, belum teruji apply. File ini sengaja tidak memasang
# resource cloud apa pun. Ia hanya memvalidasi variabel, menghitung nama
# dan topologi yang direncanakan, dan mencatat rencana itu sebagai
# terraform_data bawaan Terraform. Operator menambahkan modul provider
# pilihannya sendiri, misalnya modul jaringan, Kubernetes atau VM,
# PostgreSQL managed, Redis managed, dan secret manager, lalu
# menghubungkan output modul tersebut ke variabel di variables.tf.
#
# Secret tidak boleh di-hardcode di file .tf atau .tfvars yang masuk git.
# Isi variabel sensitif lewat secret manager, variabel CI yang terlindung,
# atau TF_VAR_ dari shell operator. State Terraform dapat memuat nilai
# sensitif, jadi simpan state di backend terenkripsi dengan akses terbatas.

terraform {
  required_version = ">= 1.4.0"

  # Backend sengaja tidak ditentukan agar skeleton tetap provider-agnostic.
  # Operator wajib mengaktifkan backend remote terenkripsi sebelum apply
  # sungguhan, misalnya backend object storage milik operator dengan
  # versioning, enkripsi, dan penguncian state.
  #
  # backend "s3" {}
  # backend "gcs" {}
  # backend "azurerm" {}
}

locals {
  name_prefix = "${var.project_name}-${var.environment}"

  common_tags = merge(
    {
      project     = var.project_name
      environment = var.environment
      managed_by  = "terraform"
      component   = "pdp-guard"
    },
    var.tags,
  )

  # Topologi yang direncanakan. Ini kontrak untuk modul provider operator,
  # bukan bukti resource sudah ada.
  planned_topology = {
    deployment_mode   = var.deployment_mode
    region            = var.region
    gateway_image     = var.gateway_image
    gateway_replicas  = var.gateway_replicas
    gateway_cpu       = var.gateway_cpu
    gateway_memory_mb = var.gateway_memory_mb
    ingress_hostname  = var.ingress_hostname
    postgres = {
      enabled         = var.postgres_enabled
      engine_version  = var.postgres_engine_version
      instance_class  = var.postgres_instance_class
      storage_gb      = var.postgres_storage_gb
      multi_az        = var.postgres_multi_az
      backup_days     = var.postgres_backup_retention_days
      publicly_access = false
    }
    redis = {
      enabled         = var.redis_enabled
      engine_version  = var.redis_engine_version
      node_type       = var.redis_node_type
      tls_enabled     = true
      publicly_access = false
    }
    network = {
      allowed_ingress_cidrs = var.allowed_ingress_cidrs
      egress_mode           = var.egress_mode
    }
  }
}

# Penanda rencana saja. Meng-apply skeleton ini hanya membuat record
# terraform_data di state, bukan gateway, database, atau Redis.
# Ganti atau lengkapi dengan modul provider operator sebelum produksi.
resource "terraform_data" "planned_topology" {
  input = local.planned_topology
}
