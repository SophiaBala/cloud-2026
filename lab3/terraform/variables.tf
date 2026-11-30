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
