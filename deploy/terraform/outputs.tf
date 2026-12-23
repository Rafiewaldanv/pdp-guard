# Output skeleton. Endpoint bernilai null sampai modul provider operator
# benar-benar membuat resource dan mengisi output ini dari resource tersebut.

output "name_prefix" {
  description = "Awalan nama resource yang direncanakan."
  value       = local.name_prefix
}

output "common_tags" {
  description = "Tag umum non-secret untuk resource operator."
  value       = local.common_tags
}

output "planned_topology" {
  description = "Topologi yang direncanakan. Ini rencana, bukan bukti resource sudah terpasang."
  value       = terraform_data.planned_topology.output
}

output "gateway_endpoint" {
  description = "Endpoint gateway setelah modul provider operator dipasang. Null pada skeleton."
  value       = null
}

output "postgres_endpoint" {
  description = "Endpoint PostgreSQL eksternal setelah modul provider operator dipasang. Null pada skeleton."
  value       = null
}

output "redis_endpoint" {
  description = "Endpoint Redis eksternal setelah modul provider operator dipasang. Null pada skeleton."
  value       = null
}

output "secret_contract" {
  description = "Nama secret yang harus dibuat operator di secret manager. Nilainya tidak pernah dikeluarkan sebagai output."
  value = [
    "PDP_API_KEY_HASH",
    "PDP_API_KEY_PEPPER",
    "PDP_UPSTREAM_API_KEY",
    "PDP_AUDIT_SIGNING_KEY",
    "DATABASE_URL",
    "REDIS_URL",
  ]
}
