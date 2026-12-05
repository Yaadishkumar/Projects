#!/usr/bin/env bash
# Render build script (runs inside rootDir: "3rd month projects/VolunteerConnect")
set -o errexit

pip install -r requirements.txt
python manage.py collectstatic --no-input
python manage.py migrate

case "${SEED_DEMO:-false}" in
  true|True|TRUE|1|yes|Yes|YES)
    python manage.py seed_demo
    ;;
esac