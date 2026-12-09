output "ingest_url" {
  value = "${aws_api_gateway_stage.v1.invoke_url}/measurements"
}

output "api_key" {
  value     = aws_api_gateway_api_key.emulator.value
  sensitive = true
}

output "queue_url" {
  value = aws_sqs_queue.measurements.url
}

output "api_base_url" {
  value = aws_api_gateway_stage.v1.invoke_url
}

output "uploads_url" {
  value = "${aws_api_gateway_stage.v1.invoke_url}/uploads"
}

output "blob_bucket" {
  value = aws_s3_bucket.blobs.bucket
}
