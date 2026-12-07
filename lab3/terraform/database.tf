data "aws_vpc" "default" {
  default = true
}

data "aws_subnets" "default" {
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.default.id]
  }
}

resource "aws_db_subnet_group" "db" {
  name       = "${var.project}-db"
  subnet_ids = data.aws_subnets.default.ids
}

resource "aws_security_group" "db" {
  name        = "${var.project}-db"
  description = "No inbound access, functions use the Data API"
  vpc_id      = data.aws_vpc.default.id
}

resource "aws_rds_cluster" "db" {
  cluster_identifier          = "${var.project}-db"
  engine                      = "aurora-postgresql"
  engine_mode                 = "provisioned"
  engine_version              = "16.13"
  database_name               = var.db_name
  master_username             = "iot_admin"
  manage_master_user_password = true
  enable_http_endpoint        = true
  db_subnet_group_name        = aws_db_subnet_group.db.name
  vpc_security_group_ids      = [aws_security_group.db.id]
  storage_encrypted           = true
  skip_final_snapshot         = true
  deletion_protection         = false
  apply_immediately           = true

  serverlessv2_scaling_configuration {
    min_capacity             = 0
    max_capacity             = var.db_max_acu
    seconds_until_auto_pause = 300
  }

  lifecycle {
    ignore_changes = [engine_version]
  }
}

resource "aws_rds_cluster_instance" "db" {
  identifier         = "${var.project}-db-1"
  cluster_identifier = aws_rds_cluster.db.id
  instance_class     = "db.serverless"
  engine             = aws_rds_cluster.db.engine
  engine_version     = aws_rds_cluster.db.engine_version

  lifecycle {
    ignore_changes = [engine_version]
  }
}
