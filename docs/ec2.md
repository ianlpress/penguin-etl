# Running the pipeline on AWS EC2

This is how I ran the published image on an EC2 instance in the AWS Academy Learner Lab. The image comes from `ghcr.io`, so the instance doesn't need the code or a build. It only needs Docker.

## 1. Launch an instance (from my laptop)

Start the Learner Lab and paste fresh credentials into `~/.aws/credentials`. Then:

```bash
IID=$(aws ec2 run-instances \
  --image-id ami-0b6d9d3d33ba97d99 \
  --instance-type t3.micro \
  --key-name vockey \
  --security-groups launch-wizard-1 \
  --tag-specifications 'ResourceType=instance,Tags=[{Key=Name,Value=penguin-etl}]' \
  --query 'Instances[0].InstanceId' --output text)
aws ec2 wait instance-running --instance-ids "$IID"
IP=$(aws ec2 describe-instances --instance-ids "$IID" \
  --query 'Reservations[0].Instances[0].PublicIpAddress' --output text)
echo "$IID $IP"
```

The AMI is Ubuntu 24.04, the same one as Lab 07. `t3.micro` is an x86 (amd64) machine, which is why the image on `ghcr.io` is built for both `linux/amd64` and `linux/arm64`.

## 2. Install Docker and run the pipeline (on the instance)

```bash
ssh -i ~/.ssh/labsuser.pem ubuntu@$IP
```

On the instance:

```bash
sudo apt-get update -y && sudo apt-get install -y docker.io
mkdir -p ~/penguin-etl/output && cd ~/penguin-etl
{
  echo "### host: $(hostname)  |  $(uname -m)  |  $(date -u)"
  echo "### instance: $(curl -s -H "X-aws-ec2-metadata-token: $(curl -s -X PUT http://169.254.169.254/latest/api/token -H 'X-aws-ec2-metadata-token-ttl-seconds: 60')" http://169.254.169.254/latest/meta-data/instance-id)"
  echo '$ sudo docker run --rm -v "$(pwd)/output:/app/output" ghcr.io/ianlpress/penguin-etl:0.1.0'
  sudo docker run --rm -v "$(pwd)/output:/app/output" ghcr.io/ianlpress/penguin-etl:0.1.0
  echo '$ ls -l output/'
  ls -l output/
  echo '$ cat output/penguin_summary.csv'
  cat output/penguin_summary.csv
} 2>&1 | tee ec2-run.txt
exit
```

The output lands in `~/penguin-etl/output` on the instance, outside the container, so it's still there after the container is removed.

## 3. Copy the evidence back (on my laptop)

```bash
scp -i ~/.ssh/labsuser.pem ubuntu@$IP:penguin-etl/ec2-run.txt results/ec2-run.txt
scp -i ~/.ssh/labsuser.pem ubuntu@$IP:penguin-etl/output/penguin_summary.csv results/ec2-penguin_summary.csv
diff results/ec2-penguin_summary.csv expected/penguin_summary.csv && echo "EC2 output matches"
```

## 4. Terminate the instance

```bash
aws ec2 terminate-instances --instance-ids "$IID"
```
