---
name: festival-install
description: Generate the three required installation-time modules for the Spectr festival case from agent/contract.md.
---
Implement only the paths listed in the request from the provided contract. Allowed paths are conflicts.py, demo_data.py, templates/schedule.html and templates/unplaced.html. Return the raw source of each file in a separate block with the requested markers. Use Flask Jinja autoescape, explicit form CSRF, SQL parameters, existing endpoints and class names. Keep date filtering server-driven. Use only the standard library and existing Jinja features.
