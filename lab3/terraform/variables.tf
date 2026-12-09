variable "region" {
  type    = string
  default = "eu-central-1"
}

variable "project" {
  type    = string
  default = "iot"
}

variable "ingest_rate_limit" {
  type    = number
  default = 200
}

variable "db_name" {
  type    = string
  default = "iot"
}

variable "db_max_acu" {
  type    = number
  default = 1
}

variable "processor_max_concurrency" {
  type    = number
  default = 2
}

variable "max_receive_count" {
  type    = number
  default = 3
}

variable "alert_email" {
  type    = string
  default = null
}

variable "upload_url_ttl" {
  type    = number
  default = 60
}

variable "download_url_ttl" {
  type    = number
  default = 300
}

variable "blob_retention_days" {
  type    = number
  default = 30
}
