resource "aws_sqs_queue" "measurements" {
  name                       = "${var.project}-measurements"
  visibility_timeout_seconds = 360
  message_retention_seconds  = 345600
  receive_wait_time_seconds  = 20
}
