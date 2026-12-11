#!/usr/bin/env bash
# 在阿里云 ECS 上生成「私有根 CA + 绑定公网 IP 的服务器证书」，供 Nginx 3001 端口
# 与安卓 APK 的 network_security_config.xml 配套使用。
# 注意：ca.key / server.key 仅保留在服务器 /etc/nginx/ssl，切勿提交到任何代码仓库。

set -euo pipefail

SERVER_IP="${1:-60.205.252.219}"
SSL_DIR="/etc/nginx/ssl"
mkdir -p "$SSL_DIR"
chmod 700 "$SSL_DIR"

echo "[1/4] 生成私有根 CA (10 年有效)..."
if [[ ! -f "$SSL_DIR/zhiyu_ca.key" || ! -f "$SSL_DIR/zhiyu_ca.crt" ]]; then
  cat > "$SSL_DIR/ca.cnf" <<'EOF'
[req]
distinguished_name = dn
x509_extensions = v3_ca
prompt = no

[dn]
C = CN
O = ZhiYu AI Care
CN = ZhiYu Private Root CA

[v3_ca]
subjectKeyIdentifier = hash
authorityKeyIdentifier = keyid:always,issuer
basicConstraints = critical, CA:TRUE, pathlen:0
keyUsage = critical, digitalSignature, cRLSign, keyCertSign
EOF
  openssl genrsa -out "$SSL_DIR/zhiyu_ca.key" 2048
  openssl req -x509 -new -nodes -key "$SSL_DIR/zhiyu_ca.key" \
    -sha256 -days 3650 -config "$SSL_DIR/ca.cnf" \
    -out "$SSL_DIR/zhiyu_ca.crt"
  chmod 600 "$SSL_DIR/zhiyu_ca.key"
fi

echo "[2/4] 签发服务器证书 (IP SAN: ${SERVER_IP}, 365 天有效)..."
cat > "$SSL_DIR/server.cnf" <<EOF
[req]
distinguished_name = dn
req_extensions = v3_req
prompt = no

[dn]
C = CN
O = ZhiYu AI Care
CN = ${SERVER_IP}

[v3_req]
basicConstraints = critical, CA:FALSE
keyUsage = critical, digitalSignature, keyEncipherment
extendedKeyUsage = serverAuth
subjectAltName = IP:${SERVER_IP}
EOF

openssl genrsa -out "$SSL_DIR/zhiyu.key" 2048
chmod 600 "$SSL_DIR/zhiyu.key"
openssl req -new -key "$SSL_DIR/zhiyu.key" -config "$SSL_DIR/server.cnf" -out "$SSL_DIR/zhiyu.csr"
openssl x509 -req -in "$SSL_DIR/zhiyu.csr" \
  -CA "$SSL_DIR/zhiyu_ca.crt" -CAkey "$SSL_DIR/zhiyu_ca.key" -CAcreateserial \
  -out "$SSL_DIR/zhiyu_leaf.crt" -days 365 -sha256 \
  -extensions v3_req -extfile "$SSL_DIR/server.cnf"

cat "$SSL_DIR/zhiyu_leaf.crt" "$SSL_DIR/zhiyu_ca.crt" > "$SSL_DIR/zhiyu.crt"

if [[ -d /opt/zhiyu/certs ]]; then
  cp "$SSL_DIR/zhiyu.crt" /opt/zhiyu/certs/server.crt
  cp "$SSL_DIR/zhiyu.key" /opt/zhiyu/certs/server.key
  chmod 600 /opt/zhiyu/certs/server.key
fi

echo "[3/4] 校验并平滑重载 Nginx..."
nginx -t
systemctl reload nginx

echo "[4/4] 完成。请将下面这段公开根证书完整复制到本地仓库："
echo "      apps/mobile-shell/android/app/src/main/res/raw/zhiyu_ca.crt"
echo "========== BEGIN PUBLIC ROOT CA =========="
cat "$SSL_DIR/zhiyu_ca.crt"
echo "=========== END PUBLIC ROOT CA ==========="
