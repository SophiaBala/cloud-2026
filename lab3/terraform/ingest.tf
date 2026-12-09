resource "aws_iam_role" "apigw_sqs" {
  name = "${var.project}-apigw-sqs"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "apigateway.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy" "apigw_sqs" {
  role = aws_iam_role.apigw_sqs.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "sqs:SendMessage"
      Resource = aws_sqs_queue.measurements.arn
    }]
  })
}

resource "aws_api_gateway_rest_api" "ingest" {
  name = "${var.project}-ingest"

  endpoint_configuration {
    types = ["REGIONAL"]
  }
}

resource "aws_api_gateway_model" "measurement" {
  rest_api_id  = aws_api_gateway_rest_api.ingest.id
  name         = "Measurement"
  content_type = "application/json"
  schema       = file("${path.module}/../schema/measurement.json")
}

resource "aws_api_gateway_request_validator" "body" {
  rest_api_id           = aws_api_gateway_rest_api.ingest.id
  name                  = "body"
  validate_request_body = true
}

resource "aws_api_gateway_resource" "measurements" {
  rest_api_id = aws_api_gateway_rest_api.ingest.id
  parent_id   = aws_api_gateway_rest_api.ingest.root_resource_id
  path_part   = "measurements"
}

resource "aws_api_gateway_method" "post_measurement" {
  rest_api_id          = aws_api_gateway_rest_api.ingest.id
  resource_id          = aws_api_gateway_resource.measurements.id
  http_method          = "POST"
  authorization        = "NONE"
  api_key_required     = true
  request_validator_id = aws_api_gateway_request_validator.body.id
  request_models       = { "application/json" = aws_api_gateway_model.measurement.name }
}

resource "aws_api_gateway_integration" "sqs" {
  rest_api_id             = aws_api_gateway_rest_api.ingest.id
  resource_id             = aws_api_gateway_resource.measurements.id
  http_method             = aws_api_gateway_method.post_measurement.http_method
  type                    = "AWS"
  integration_http_method = "POST"
  uri                     = "arn:aws:apigateway:${var.region}:sqs:path/${data.aws_caller_identity.current.account_id}/${aws_sqs_queue.measurements.name}"
  credentials             = aws_iam_role.apigw_sqs.arn
  passthrough_behavior    = "NEVER"

  request_parameters = {
    "integration.request.header.Content-Type" = "'application/x-www-form-urlencoded'"
  }

  request_templates = {
    "application/json" = "Action=SendMessage&MessageBody=$util.urlEncode($input.body)"
  }
}

resource "aws_api_gateway_method_response" "accepted" {
  rest_api_id = aws_api_gateway_rest_api.ingest.id
  resource_id = aws_api_gateway_resource.measurements.id
  http_method = aws_api_gateway_method.post_measurement.http_method
  status_code = "202"
}

resource "aws_api_gateway_method_response" "failed" {
  rest_api_id = aws_api_gateway_rest_api.ingest.id
  resource_id = aws_api_gateway_resource.measurements.id
  http_method = aws_api_gateway_method.post_measurement.http_method
  status_code = "500"
}

resource "aws_api_gateway_integration_response" "accepted" {
  rest_api_id = aws_api_gateway_rest_api.ingest.id
  resource_id = aws_api_gateway_resource.measurements.id
  http_method = aws_api_gateway_method.post_measurement.http_method
  status_code = aws_api_gateway_method_response.accepted.status_code

  response_templates = {
    "application/json" = jsonencode({ message_id = "$input.path('$.SendMessageResponse.SendMessageResult.MessageId')" })
  }

  depends_on = [aws_api_gateway_integration.sqs]
}

resource "aws_api_gateway_integration_response" "failed" {
  rest_api_id       = aws_api_gateway_rest_api.ingest.id
  resource_id       = aws_api_gateway_resource.measurements.id
  http_method       = aws_api_gateway_method.post_measurement.http_method
  status_code       = aws_api_gateway_method_response.failed.status_code
  selection_pattern = "[45]\\d{2}"

  response_templates = {
    "application/json" = jsonencode({ message = "Queue is unavailable" })
  }

  depends_on = [aws_api_gateway_integration.sqs]
}

resource "aws_api_gateway_gateway_response" "bad_body" {
  rest_api_id   = aws_api_gateway_rest_api.ingest.id
  response_type = "BAD_REQUEST_BODY"
  status_code   = "400"

  response_templates = {
    "application/json" = "{\"message\": \"Invalid request body\", \"details\": \"$context.error.validationErrorString\"}"
  }
}

resource "aws_api_gateway_deployment" "ingest" {
  rest_api_id = aws_api_gateway_rest_api.ingest.id

  triggers = {
    redeploy = sha1(jsonencode([
      file("${path.module}/../schema/measurement.json"),
      file("${path.module}/../schema/upload.json"),
      aws_api_gateway_method.post_measurement.id,
      aws_api_gateway_integration.sqs.uri,
      aws_api_gateway_integration.sqs.request_templates,
      aws_api_gateway_integration_response.accepted.response_templates,
      aws_api_gateway_integration_response.failed.response_templates,
      aws_api_gateway_gateway_response.bad_body.response_templates,
      aws_api_gateway_method.get_history.id,
      aws_api_gateway_integration.history.uri,
      aws_api_gateway_method.post_upload.id,
      aws_api_gateway_integration.uploads.uri,
    ]))
  }

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_api_gateway_stage" "v1" {
  rest_api_id   = aws_api_gateway_rest_api.ingest.id
  deployment_id = aws_api_gateway_deployment.ingest.id
  stage_name    = "v1"
}

resource "aws_api_gateway_api_key" "emulator" {
  name = "${var.project}-emulator"
}

resource "aws_api_gateway_usage_plan" "emulator" {
  name = "${var.project}-emulator"

  api_stages {
    api_id = aws_api_gateway_rest_api.ingest.id
    stage  = aws_api_gateway_stage.v1.stage_name
  }

  throttle_settings {
    rate_limit  = var.ingest_rate_limit
    burst_limit = var.ingest_rate_limit * 2
  }
}

resource "aws_api_gateway_usage_plan_key" "emulator" {
  key_id        = aws_api_gateway_api_key.emulator.id
  key_type      = "API_KEY"
  usage_plan_id = aws_api_gateway_usage_plan.emulator.id
}
