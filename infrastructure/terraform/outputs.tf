output "api_url" {
  value = google_cloud_run_v2_service.api.uri
}

output "gateway_url" {
  value = google_cloud_run_v2_service.gateway.uri
}

output "media_stream_public_url" {
  value = "wss://${local.prefix}-gateway-${var.project_id}.${var.region}.run.app/v1/sessions"
}

output "database_connection_name" {
  value = google_sql_database_instance.postgres.connection_name
}

output "database_url_hint" {
  description = "Store the real value in Secret Manager; password never printed here"
  value       = "postgresql+asyncpg://robinx:<password>@/${google_sql_database.robinx.name}?host=/cloudsql/${google_sql_database_instance.postgres.connection_name}"
}

output "redis_host" {
  value = google_redis_instance.cache.host
}

output "recordings_bucket" {
  value = google_storage_bucket.recordings.name
}

output "pubsub_topic" {
  value = google_pubsub_topic.call_events.name
}

output "secrets_to_fill" {
  description = "Create versions for these before the first deploy"
  value       = [for s in google_secret_manager_secret.external : s.secret_id]
}
