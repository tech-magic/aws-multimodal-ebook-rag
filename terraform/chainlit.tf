resource "aws_security_group" "chainlit_sg" {
  name   = "${local.prefix}-chainlit-sg"
  vpc_id = aws_vpc.main.id

  ingress {
    description = "Chainlit Web UI"
    from_port   = 8000
    to_port     = 8000
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  ingress {
    description = "SSH Bastion/Deploy Entry"
    from_port   = 22
    to_port     = 22
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = { Name = "${local.prefix}-chainlit-sg" }
}

resource "aws_iam_role" "chainlit_role" {
  name = "${local.prefix}-chainlit-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action    = "sts:AssumeRole"
      Effect    = "Allow"
      Principal = { Service = "ec2.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy" "chainlit_bedrock_efs" {
  name = "${local.prefix}-chainlit-policy"
  role = aws_iam_role.chainlit_role.id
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

resource "aws_iam_instance_profile" "chainlit_profile" {
  name = "${local.prefix}-chainlit-profile"
  role = aws_iam_role.chainlit_role.name
}

resource "aws_instance" "chainlit" {
  ami                    = data.aws_ami.ubuntu_2404.id
  instance_type          = "t3.large"
  subnet_id              = aws_subnet.public_a.id
  vpc_security_group_ids = [aws_security_group.chainlit_sg.id]
  iam_instance_profile   = aws_iam_instance_profile.chainlit_profile.name
  key_name               = var.key_pair_name

  root_block_device {
    volume_size = 40
    volume_type = "gp3"
    encrypted   = true
  }

  tags = { Name = "${local.prefix}-chainlit-node" }
}

resource "local_file" "ansible_inventory" {
  filename = "${path.module}/../ansible/inventory.ini"
  content  = <<-EOT
[chainlit]
${aws_instance.chainlit.public_ip} ansible_user=ubuntu ansible_ssh_private_key_file=${var.ssh_private_key_path}

[lightrag]
${aws_instance.lightrag.private_ip} ansible_user=ubuntu ansible_ssh_common_args='-o ProxyJump=ubuntu@${aws_instance.chainlit.public_ip}'

[pixelrag]
${aws_instance.pixelrag.private_ip} ansible_user=ubuntu ansible_ssh_common_args='-o ProxyJump=ubuntu@${aws_instance.chainlit.public_ip}'

[postgres]
${aws_instance.postgres.private_ip} ansible_user=ubuntu ansible_ssh_common_args='-o ProxyJump=ubuntu@${aws_instance.chainlit.public_ip}'

[all:vars]
efs_id=${aws_efs_file_system.bookstore_fs.id}
postgres_host=${aws_instance.postgres.private_ip}
lightrag_host=${aws_instance.lightrag.private_ip}
pixelrag_host=${aws_instance.pixelrag.private_ip}
db_password=${var.db_password}
EOT
}

output "chainlit_url" {
  value = "http://${aws_instance.chainlit.public_ip}:8000"
}