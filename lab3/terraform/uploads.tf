resource "aws_iam_role" "uploads" {
  name               = "${var.project}-uploads"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

resource "aws_iam_role_policy" "uploads" {
  role = aws_iam_role.uploads.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${aws_cloudwatch_log_group.uploads.arn}:*"
      },
      {
        Effect   = "Allow"
        Action   = ["s3:PutObject"]
        Resource = "${aws_s3_bucket.blobs.arn}/camera/*"
      },
    ]
  })
}

resource "aws_cloudwatch_log_group" "uploads" {
  name              = "/aws/lambda/${var.project}-uploads"
  retention_in_days = 7
}

resource "aws_lambda_function" "uploads" {
  function_name    = "${var.project}-uploads"
  role             = aws_iam_role.uploads.arn
  runtime          = "python3.12"
  handler          = "uploads.handler"
  filename         = data.archive_file.functions.output_path
  source_code_hash = data.archive_file.functions.output_base64sha256
  timeout          = 10
  memory_size      = 128

  environment {
    variables = {
      BLOB_BUCKET    = aws_s3_bucket.blobs.bucket
      UPLOAD_URL_TTL = var.upload_url_ttl
    }
  }

  depends_on = [aws_cloudwatch_log_group.uploads, aws_iam_role_policy.uploads]
}

resource "aws_lambda_permission" "uploads_apigw" {
  statement_id  = "AllowApiGatewayInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.uploads.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_api_gateway_rest_api.ingest.execution_arn}/*/POST/uploads"
}

resource "aws_api_gateway_model" "upload" {
  rest_api_id  = aws_api_gateway_rest_api.ingest.id
  name         = "UploadRequest"
  content_type = "application/json"
  schema       = file("${path.module}/../schema/upload.json")
}

resource "aws_api_gateway_resource" "uploads" {
  rest_api_id = aws_api_gateway_rest_api.ingest.id
  parent_id   = aws_api_gateway_rest_api.ingest.root_resource_id
  path_part   = "uploads"
}

resource "aws_api_gateway_method" "post_upload" {
  rest_api_id          = aws_api_gateway_rest_api.ingest.id
  resource_id          = aws_api_gateway_resource.uploads.id
  http_method          = "POST"
  authorization        = "NONE"
  api_key_required     = true
  request_validator_id = aws_api_gateway_request_validator.body.id
  request_models       = { "application/json" = aws_api_gateway_model.upload.name }
}

resource "aws_api_gateway_integration" "uploads" {
  rest_api_id             = aws_api_gateway_rest_api.ingest.id
  resource_id             = aws_api_gateway_resource.uploads.id
  http_method             = aws_api_gateway_method.post_upload.http_method
  type                    = "AWS_PROXY"
  integration_http_method = "POST"
  uri                     = aws_lambda_function.uploads.invoke_arn
}
