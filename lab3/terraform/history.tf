resource "aws_iam_role" "history" {
  name               = "${var.project}-history"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

resource "aws_iam_role_policy" "history" {
  role = aws_iam_role.history.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${aws_cloudwatch_log_group.history.arn}:*"
      },
      {
        Effect   = "Allow"
        Action   = ["rds-data:ExecuteStatement"]
        Resource = aws_rds_cluster.db.arn
      },
      {
        Effect   = "Allow"
        Action   = ["dynamodb:Query"]
        Resource = aws_dynamodb_table.raw.arn
      },
      {
        Effect   = "Allow"
        Action   = ["s3:GetObject"]
        Resource = "${aws_s3_bucket.blobs.arn}/camera/*"
      },
      {
        Effect   = "Allow"
        Action   = ["secretsmanager:GetSecretValue"]
        Resource = aws_rds_cluster.db.master_user_secret[0].secret_arn
      },
    ]
  })
}

resource "aws_cloudwatch_log_group" "history" {
  name              = "/aws/lambda/${var.project}-history"
  retention_in_days = 7
}

resource "aws_lambda_function" "history" {
  function_name    = "${var.project}-history"
  role             = aws_iam_role.history.arn
  runtime          = "python3.12"
  handler          = "history.handler"
  filename         = data.archive_file.functions.output_path
  source_code_hash = data.archive_file.functions.output_base64sha256
  timeout          = 28
  memory_size      = 256

  environment {
    variables = {
      DB_CLUSTER_ARN   = aws_rds_cluster.db.arn
      DB_SECRET_ARN    = aws_rds_cluster.db.master_user_secret[0].secret_arn
      DB_NAME          = var.db_name
      RAW_TABLE        = aws_dynamodb_table.raw.name
      BLOB_BUCKET      = aws_s3_bucket.blobs.bucket
      DOWNLOAD_URL_TTL = var.download_url_ttl
    }
  }

  depends_on = [aws_cloudwatch_log_group.history, aws_iam_role_policy.history]
}

resource "aws_lambda_permission" "history_apigw" {
  statement_id  = "AllowApiGatewayInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.history.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_api_gateway_rest_api.ingest.execution_arn}/*/GET/sensors/*/history"
}

resource "aws_api_gateway_resource" "sensors" {
  rest_api_id = aws_api_gateway_rest_api.ingest.id
  parent_id   = aws_api_gateway_rest_api.ingest.root_resource_id
  path_part   = "sensors"
}

resource "aws_api_gateway_resource" "sensor" {
  rest_api_id = aws_api_gateway_rest_api.ingest.id
  parent_id   = aws_api_gateway_resource.sensors.id
  path_part   = "{sensor_id}"
}

resource "aws_api_gateway_resource" "history" {
  rest_api_id = aws_api_gateway_rest_api.ingest.id
  parent_id   = aws_api_gateway_resource.sensor.id
  path_part   = "history"
}

resource "aws_api_gateway_method" "get_history" {
  rest_api_id      = aws_api_gateway_rest_api.ingest.id
  resource_id      = aws_api_gateway_resource.history.id
  http_method      = "GET"
  authorization    = "NONE"
  api_key_required = true

  request_parameters = {
    "method.request.path.sensor_id" = true
  }
}

resource "aws_api_gateway_integration" "history" {
  rest_api_id             = aws_api_gateway_rest_api.ingest.id
  resource_id             = aws_api_gateway_resource.history.id
  http_method             = aws_api_gateway_method.get_history.http_method
  type                    = "AWS_PROXY"
  integration_http_method = "POST"
  uri                     = aws_lambda_function.history.invoke_arn
}
