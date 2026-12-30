# Image pour la place de marché DigitalOcean. Voir LISEZMOI.md.
packer {
  required_plugins {
    digitalocean = {
      version = ">= 1.4.0"
      source  = "github.com/digitalocean/digitalocean"
    }
  }
}

variable "outils" {
  description = "Dossier local du dépôt digitalocean/marketplace-partners"
  type        = string
}

source "digitalocean" "ubuntu" {
  # Le jeton vient de la variable d'environnement DIGITALOCEAN_TOKEN, jamais de ce fichier.
  image         = "ubuntu-24-04-x64"
  region        = "fra1"
  size          = "s-1vcpu-1gb"
  ssh_username  = "root"
  snapshot_name = "ma-conso-${formatdate("YYYYMMDD-hhmm", timestamp())}"
}

build {
  sources = ["source.digitalocean.ubuntu"]
  provisioner "shell" {
    inline = ["cloud-init status --wait"]
  }
  provisioner "shell" {
    script          = "../installer.sh"
    execute_command = "chmod +x {{ .Path }}; {{ .Vars }} {{ .Path }} preparer"
  }
  provisioner "file" {
    source      = "001_ma-conso"
    destination = "/var/lib/cloud/scripts/per-instance/001_ma-conso"
  }
  provisioner "shell" {
    inline = ["chmod 755 /var/lib/cloud/scripts/per-instance/001_ma-conso"]
  }
  # Nettoyage et contrôle officiels de DigitalOcean : l'image ne contient ni clé, ni mot de passe, ni journal.
  provisioner "shell" {
    scripts = ["${var.outils}/scripts/90-cleanup.sh", "${var.outils}/scripts/99-img-check.sh"]
  }
}
