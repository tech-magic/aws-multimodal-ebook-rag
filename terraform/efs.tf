resource "aws_security_group" "efs_sg" {
  name   = "${local.prefix}-efs-sg"
  vpc_id = aws_vpc.main.id

  ingress {
    from_port   = 2049
    to_port     = 2049
    protocol    = "tcp"
    cidr_blocks = [aws_vpc.main.cidr_block]
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = { Name = "${local.prefix}-efs-sg" }
}

resource "aws_efs_file_system" "bookstore_fs" {
  creation_token = "${local.prefix}-efs"
  encrypted      = true
  tags           = { Name = "${local.prefix}-efs" }
}

resource "aws_efs_mount_target" "private_a" {
  file_system_id  = aws_efs_file_system.bookstore_fs.id
  subnet_id       = aws_subnet.private_a.id
  security_groups = [aws_security_group.efs_sg.id]
}

resource "aws_efs_mount_target" "private_b" {
  file_system_id  = aws_efs_file_system.bookstore_fs.id
  subnet_id       = aws_subnet.private_b.id
  security_groups = [aws_security_group.efs_sg.id]
}