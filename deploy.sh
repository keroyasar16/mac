#!/bin/bash
# Goalcheck VDS Deployment Script
# Usage: ./deploy.sh [production|staging]

set -euo pipefail

# Configuration
APP_NAME="goalcheck"
APP_USER="goalcheck"
APP_DIR="/opt/goalcheck"
REPO_URL="https://github.com/keroyasar16/mac.git"
BRANCH="main"
DOMAIN="goalcheck.org"
EMAIL="admin@goalcheck.org"  # Change this for Let's Encrypt notifications

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

log_info() {
    echo -e "${GREEN}[INFO]${NC} $1"
}

log_warn() {
    echo -e "${YELLOW}[WARN]${NC} $1"
}

log_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

check_root() {
    if [[ $EUID -ne 0 ]]; then
        log_error "This script must be run as root (use sudo)"
        exit 1
    fi
}

install_dependencies() {
    log_info "Installing system dependencies..."
    apt-get update
    apt-get install -y \
        docker.io \
        docker-compose \
        nginx \
        certbot \
        python3-certbot-nginx \
        git \
        curl \
        ufw

    # Enable and start Docker
    systemctl enable docker
    systemctl start docker

    # Add current user to docker group
    usermod -aG docker $SUDO_USER || true
}

setup_firewall() {
    log_info "Configuring firewall..."
    ufw --force enable
    ufw allow ssh
    ufw allow 80/tcp
    ufw allow 443/tcp
    ufw status
}

create_app_user() {
    log_info "Creating application user..."
    if ! id "$APP_USER" &>/dev/null; then
        useradd -r -s /bin/bash -d "$APP_DIR" -m "$APP_USER"
        log_info "User $APP_USER created"
    else
        log_info "User $APP_USER already exists"
    fi
}

clone_repository() {
    log_info "Cloning repository..."
    if [[ -d "$APP_DIR/.git" ]]; then
        log_info "Repository exists, pulling latest changes..."
        cd "$APP_DIR"
        sudo -u "$APP_USER" git fetch origin
        sudo -u "$APP_USER" git reset --hard "origin/$BRANCH"
    else
        sudo -u "$APP_USER" git clone -b "$BRANCH" "$REPO_URL" "$APP_DIR"
    fi
}

setup_env_file() {
    log_info "Setting up environment file..."
    if [[ ! -f "$APP_DIR/.env" ]]; then
        sudo -u "$APP_USER" cp "$APP_DIR/.env.example" "$APP_DIR/.env"
        log_warn "Created .env from example. Please edit $APP_DIR/.env with your actual values!"
        log_warn "Required variables: LEGAL_OPERATOR, LEGAL_EMAIL, LEGAL_ADDRESS, LEGAL_RETENTION, LEGAL_PROCESSORS, LEGAL_TRANSFERS"
    else
        log_info ".env file already exists"
    fi
}

setup_docker_compose() {
    log_info "Setting up Docker Compose..."
    cd "$APP_DIR"

    # Create necessary directories
    sudo -u "$APP_USER" mkdir -p logs data certbot/conf certbot/www

    # Build and start containers
    log_info "Building Docker image..."
    docker-compose build --no-cache

    log_info "Starting containers..."
    docker-compose up -d
}

setup_nginx_ssl() {
    log_info "Setting up Nginx with SSL..."

    # Copy nginx config
    cp "$APP_DIR/nginx.conf" /etc/nginx/nginx.conf

    # Test nginx config
    nginx -t

    # Start nginx
    systemctl enable nginx
    systemctl restart nginx

    # Obtain SSL certificate
    log_info "Obtaining SSL certificate from Let's Encrypt..."
    certbot --nginx -d "$DOMAIN" -d "www.$DOMAIN" \
        --non-interactive \
        --agree-tos \
        --email "$EMAIL" \
        --redirect \
        --hsts \
        --staple-ocsp \
        --must-staple

    # Setup auto-renewal
    systemctl enable certbot.timer
    systemctl start certbot.timer
}

verify_deployment() {
    log_info "Verifying deployment..."
    sleep 5

    # Check containers
    cd "$APP_DIR"
    docker-compose ps

    # Check health endpoint
    if curl -f -s "http://localhost:8000/healthz" > /dev/null; then
        log_info "Application health check passed (local)"
    else
        log_error "Application health check failed (local)"
        docker-compose logs goalcheck
        return 1
    fi

    # Check HTTPS
    if curl -f -s "https://$DOMAIN/healthz" > /dev/null; then
        log_info "HTTPS health check passed"
    else
        log_warn "HTTPS health check failed - check DNS and SSL"
    fi
}

main() {
    local env="${1:-production}"

    log_info "Starting Goalcheck deployment for $env environment..."

    check_root
    install_dependencies
    setup_firewall
    create_app_user
    clone_repository
    setup_env_file
    setup_docker_compose
    setup_nginx_ssl
    verify_deployment

    log_info "Deployment completed successfully!"
    log_info "Application is running at: https://$DOMAIN"
    log_info ""
    log_info "IMPORTANT: Edit $APP_DIR/.env with your legal information before going live!"
    log_info "Check logs with: docker-compose -f $APP_DIR/docker-compose.yml logs -f"
}

main "$@"