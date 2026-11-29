resource "aws_security_group" "pixelrag_sg" {
  name   = "${local.prefix}-pixelrag-sg"
  vpc_id = aws_vpc.main.id

  ingress {
    description = "PixelRAG API from VPC"
    from_port   = 8010
    to_port     = 8010
    protocol    = "tcp"
    cidr_blocks = [aws_vpc.main.cidr_block]
  }

  ingress {
    from_port   = 22
    to_port     = 22
    protocol    = "tcp"
    cidr_blocks = [aws_vpc.main.cidr_block]
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = { Name = "${local.prefix}-pixelrag-sg" }
}

resource "aws_iam_role" "pixelrag_role" {
  name = "${local.prefix}-pixelrag-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action    = "sts:AssumeRole"
      Effect    = "Allow"
      Principal = { Service = "ec2.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy" "pixelrag_bedrock_efs" {
  name = "${local.prefix}-pixelrag-policy"
  role = aws_iam_role.pixelrag_role.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"]
        Resource = "*"
      },
      {
        Effect   = "Allow"
        Action   = ["elasticfilesystem:ClientMount", "elasticfilesystem:ClientWrite"]
        Resource = aws_efs_file_system.bookstore_fs.arn
      }
    ]
  })
}

resource "aws_iam_instance_profile" "pixelrag_profile" {
  name = "${local.prefix}-pixelrag-profile"
  role = aws_iam_role.pixelrag_role.name
}

resource "aws_instance" "pixelrag" {
  ami                    = data.aws_ami.ubuntu_2404.id
  instance_type          = "g4dn.xlarge" # GPU for ColPali/PixelRAG vision page embeddings
  subnet_id              = aws_subnet.private_a.id
  vpc_security_group_ids = [aws_security_group.pixelrag_sg.id]
  iam_instance_profile   = aws_iam_instance_profile.pixelrag_profile.name
  key_name               = var.key_pair_name

  root_block_device {
    volume_size = 80
    volume_type = "gp3"
    encrypted   = true
  }

  tags = { Name = "${local.prefix}-pixelrag-node" }
}