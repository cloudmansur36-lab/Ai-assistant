terraform {
  required_version = ">= 1.6"
  required_providers {
    google      = { source = "hashicorp/google", version = "~> 6.10" }
    google-beta = { source = "hashicorp/google-beta", version = "~> 6.10" }
    random      = { source = "hashicorp/random", version = "~> 3.6" }
  }
  # Remote state: create the bucket once, then uncomment.
  # backend "gcs" {
  #   bucket = "YOUR-TF-STATE-BUCKET"
  #   prefix = "robinx"
  # }
}

provider "google" {
  project = var.project_id
  region  = var.region
}

provider "google-beta" {
  project = var.project_id
  region  = var.region
}

locals {
  prefix = "${var.app_name}-${var.environment}"
  labels = {
    app         = var.app_name
    environment = var.environment
    managed_by  = "terraform"
  }
  apis = [
    "run.googleapis.com",
    "sqladmin.googleapis.com",
    "redis.googleapis.com",
    "storage.googleapis.com",
    "pubsub.googleapis.com",
    "cloudtasks.googleapis.com",
    "secretmanager.googleapis.com",
    "logging.googleapis.com",
    "monitoring.googleapis.com",
    "artifactregistry.googleapis.com",
    "cloudbuild.googleapis.com",
    "vpcaccess.googleapis.com",
    "identitytoolkit.googleapis.com",
    "firebase.googleapis.com",
    "fcm.googleapis.com",
    "aiplatform.googleapis.com",
  ]
}

resource "google_project_service" "enabled" {
  for_each           = toset(local.apis)
  service            = each.value
  disable_on_destroy = false
}

# --- networking ------------------------------------------------------------
resource "google_compute_network" "vpc" {
  name                    = "${local.prefix}-vpc"
  auto_create_subnetworks = false
  depends_on              = [google_project_service.enabled]
}

resource "google_compute_subnetwork" "subnet" {
  name          = "${local.prefix}-subnet"
  region        = var.region
  network       = google_compute_network.vpc.id
  ip_cidr_range = "10.20.0.0/24"
}

resource "google_vpc_access_connector" "connector" {
  name          = "${local.prefix}-conn"
  region        = var.region
  network       = google_compute_network.vpc.name
  ip_cidr_range = "10.8.0.0/28"
  depends_on    = [google_project_service.enabled]
}

resource "google_compute_global_address" "private_ip" {
  name          = "${local.prefix}-sql-ip"
  purpose       = "VPC_PEERING"
  address_type  = "INTERNAL"
  prefix_length = 16
  network       = google_compute_network.vpc.id
}

resource "google_service_networking_connection" "private_vpc" {
  network                 = google_compute_network.vpc.id
  service                 = "servicenetworking.googleapis.com"
  reserved_peering_ranges = [google_compute_global_address.private_ip.name]
}

# --- database --------------------------------------------------------------
resource "random_password" "db" {
  length  = 32
  special = false
}

resource "google_sql_database_instance" "postgres" {
  name                = "${local.prefix}-pg"
  database_version    = "POSTGRES_16"
  region              = var.region
  deletion_protection = var.environment == "production"
  depends_on          = [google_service_networking_connection.private_vpc]

  settings {
    tier              = var.db_tier
    availability_type = var.environment == "production" ? "REGIONAL" : "ZONAL"
    disk_autoresize   = true
    ip_configuration {
      ipv4_enabled                                  = false
      private_network                               = google_compute_network.vpc.id
      enable_private_path_for_google_cloud_services = true
    }
    backup_configuration {
      enabled                        = true
      point_in_time_recovery_enabled = var.environment == "production"
      start_time                     = "18:30" # 00:00 IST
    }
    insights_config { query_insights_enabled = true }
    user_labels = local.labels
  }
}

resource "google_sql_database" "robinx" {
  name     = "robinx"
  instance = google_sql_database_instance.postgres.name
}

resource "google_sql_user" "app" {
  name     = "robinx"
  instance = google_sql_database_instance.postgres.name
  password = random_password.db.result
}

# --- redis -----------------------------------------------------------------
resource "google_redis_instance" "cache" {
  name               = "${local.prefix}-redis"
  tier               = var.environment == "production" ? "STANDARD_HA" : "BASIC"
  memory_size_gb     = var.redis_memory_gb
  region             = var.region
  redis_version      = "REDIS_7_0"
  authorized_network = google_compute_network.vpc.id
  labels             = local.labels
}

# --- storage / pubsub / tasks ---------------------------------------------
resource "google_storage_bucket" "recordings" {
  name                        = "${local.prefix}-recordings"
  location                    = var.region
  uniform_bucket_level_access = true
  force_destroy               = var.environment != "production"
  lifecycle_rule {
    condition { age = 180 }
    action { type = "Delete" }
  }
  versioning { enabled = false }
  labels = local.labels
}

resource "google_pubsub_topic" "call_events" {
  name   = "${local.prefix}-call-events"
  labels = local.labels
}

resource "google_pubsub_subscription" "call_events_worker" {
  name                       = "${local.prefix}-call-events-worker"
  topic                      = google_pubsub_topic.call_events.id
  ack_deadline_seconds       = 60
  message_retention_duration = "86400s"
  retry_policy {
    minimum_backoff = "10s"
    maximum_backoff = "600s"
  }
}

resource "google_cloud_tasks_queue" "async" {
  name     = "${local.prefix}-async"
  location = var.region
  rate_limits { max_concurrent_dispatches = 20 }
  retry_config {
    max_attempts  = 5
    min_backoff   = "5s"
    max_backoff   = "300s"
    max_doublings = 4
  }
}

# --- secrets ---------------------------------------------------------------
resource "random_password" "app_secret" {
  length  = 48
  special = false
}

resource "random_password" "internal_token" {
  length  = 40
  special = false
}

locals {
  secrets = {
    SECRET_KEY            = random_password.app_secret.result
    INTERNAL_SERVICE_TOKEN = random_password.internal_token.result
    TELEPHONY_WEBHOOK_SECRET = random_password.app_secret.result
  }
}

resource "google_secret_manager_secret" "secrets" {
  for_each  = local.secrets
  secret_id = "${local.prefix}-${lower(each.key)}"
  replication { auto {} }
  labels = local.labels
}

resource "google_secret_manager_secret_version" "values" {
  for_each    = local.secrets
  secret      = google_secret_manager_secret.secrets[each.key].id
  secret_data = each.value
}

# Populated manually (they require third-party accounts):
resource "google_secret_manager_secret" "external" {
  for_each  = toset(["DATABASE_URL", "FREEBUFF_API_KEY", "GEMINI_API_KEY", "EXOTEL_API_TOKEN", "EXOTEL_API_KEY", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET", "FCM_SERVER_KEY"])
  secret_id = "${local.prefix}-${lower(each.value)}"
  replication { auto {} }
  labels = local.labels
}

# --- service accounts & Cloud Run -----------------------------------------
resource "google_service_account" "api" {
  account_id   = "${local.prefix}-api"
  display_name = "RobinX API"
}

resource "google_service_account" "gateway" {
  account_id   = "${local.prefix}-gateway"
  display_name = "RobinX Voice Gateway"
}

resource "google_project_iam_member" "api_sql" {
  project = var.project_id
  role    = "roles/cloudsql.client"
  member  = "serviceAccount:${google_service_account.api.email}"
}

resource "google_project_iam_member" "api_secrets" {
  project = var.project_id
  role    = "roles/secretmanager.secretAccessor"
  member  = "serviceAccount:${google_service_account.api.email}"
}

resource "google_project_iam_member" "gateway_secrets" {
  project = var.project_id
  role    = "roles/secretmanager.secretAccessor"
  member  = "serviceAccount:${google_service_account.gateway.email}"
}

resource "google_storage_bucket_iam_member" "api_recordings" {
  bucket = google_storage_bucket.recordings.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.api.email}"
}

resource "google_project_iam_member" "api_pubsub" {
  project = var.project_id
  role    = "roles/pubsub.publisher"
  member  = "serviceAccount:${google_service_account.api.email}"
}

resource "google_cloud_run_v2_service" "api" {
  name                = "${local.prefix}-api"
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL"
  deletion_protection = var.environment == "production"
  labels              = local.labels

  template {
    service_account = google_service_account.api.email
    scaling {
      min_instance_count = var.api_min_instances
      max_instance_count = 20
    }
    vpc_access {
      connector = google_vpc_access_connector.connector.id
      egress    = "PRIVATE_RANGES_ONLY"
    }
    containers {
      image = "${var.region}-docker.pkg.dev/${var.project_id}/${var.app_name}/api:${var.image_tag}"
      ports { container_port = 8080 }
      resources {
        limits = { cpu = "2", memory = "1Gi" }
        cpu_idle = true
      }
      env {
        name  = "ENV"
        value = var.environment
      }
      env {
        name  = "TELEPHONY_PROVIDER"
        value = var.telephony_provider
      }
      env {
        name  = "API_BASE_URL"
        value = "https://${local.prefix}-api-${var.project_id}.${var.region}.run.app"
      }
      env {
        name  = "MEDIA_STREAM_PUBLIC_URL"
        value = "wss://${local.prefix}-gateway-${var.project_id}.${var.region}.run.app/v1/sessions"
      }
      dynamic "env" {
        for_each = local.secrets
        content {
          name = env.key
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.secrets[env.key].secret_id
              version = "latest"
            }
          }
        }
      }
      env {
        name  = "AI_TEXT_PROVIDER"
        value = "freebuff"
      }
      dynamic "env" {
        for_each = toset(["FREEBUFF_API_KEY"])
        content {
          name = env.value
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.external[env.value].secret_id
              version = "latest"
            }
          }
        }
      }
    }
  }
}

resource "google_cloud_run_v2_service" "gateway" {
  name                = "${local.prefix}-gateway"
  location            = var.region
  ingress             = "INGRESS_TRAFFIC_ALL"
  deletion_protection = var.environment == "production"
  labels              = local.labels

  template {
    service_account = google_service_account.gateway.email
    # A media gateway holds one WebSocket per call: long timeout, no CPU
    # throttling between frames, and at least one warm instance.
    timeout                          = "3600s"
    session_affinity                 = true
    max_instance_request_concurrency = 250
    scaling {
      min_instance_count = var.gateway_min_instances
      max_instance_count = 10
    }
    containers {
      image = "${var.region}-docker.pkg.dev/${var.project_id}/${var.app_name}/gateway:${var.image_tag}"
      ports { container_port = 8080 }
      resources {
        limits = { cpu = "2", memory = "1Gi" }
        cpu_idle = false
      }
      env {
        name  = "ENV"
        value = var.environment
      }
      env {
        name  = "BACKEND_BASE_URL"
        value = "https://${local.prefix}-api-${var.project_id}.${var.region}.run.app"
      }
      env {
        name = "INTERNAL_SERVICE_TOKEN"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.secrets["INTERNAL_SERVICE_TOKEN"].secret_id
            version = "latest"
          }
        }
      }
      env {
        name = "GEMINI_API_KEY"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.external["GEMINI_API_KEY"].secret_id
            version = "latest"
          }
        }
      }
    }
  }
}

resource "google_cloud_run_v2_service_iam_member" "api_public" {
  project  = var.project_id
  location = var.region
  name     = google_cloud_run_v2_service.api.name
  role     = "roles/run.invoker"
  member   = "allUsers"
}

resource "google_cloud_run_v2_service_iam_member" "gateway_public" {
  project  = var.project_id
  location = var.region
  name     = google_cloud_run_v2_service.gateway.name
  role     = "roles/run.invoker"
  member   = "allUsers"
}

# --- monitoring ------------------------------------------------------------
resource "google_monitoring_notification_channel" "email" {
  display_name = "RobinX on-call"
  type         = "email"
  labels       = { email_address = "owner@example.com" } # replace with the owner's address
}

resource "google_monitoring_alert_policy" "api_5xx" {
  display_name = "${local.prefix} API 5xx rate"
  combiner     = "OR"
  conditions {
    display_name = "5xx above 2% for 5 minutes"
    condition_threshold {
      filter          = "resource.type=\"cloud_run_revision\" AND resource.labels.service_name=\"${local.prefix}-api\" AND metric.type=\"run.googleapis.com/request_count\" AND metric.labels.response_code_class=\"5xx\""
      duration        = "300s"
      comparison      = "COMPARISON_GT"
      threshold_value = 5
      aggregations {
        alignment_period   = "60s"
        per_series_aligner = "ALIGN_RATE"
      }
    }
  }
  notification_channels = [google_monitoring_notification_channel.email.id]
  alert_strategy { auto_close = "1800s" }
}

resource "google_monitoring_alert_policy" "gateway_instances" {
  display_name = "${local.prefix} gateway has no warm instance"
  combiner     = "OR"
  conditions {
    display_name = "Gateway instance count below 1"
    condition_threshold {
      filter          = "resource.type=\"cloud_run_revision\" AND resource.labels.service_name=\"${local.prefix}-gateway\" AND metric.type=\"run.googleapis.com/container/instance_count\""
      duration        = "120s"
      comparison      = "COMPARISON_LT"
      threshold_value = 1
      aggregations {
        alignment_period   = "60s"
        per_series_aligner = "ALIGN_MAX"
      }
    }
  }
  notification_channels = [google_monitoring_notification_channel.email.id]
}
