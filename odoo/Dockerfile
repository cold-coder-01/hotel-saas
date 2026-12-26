FROM docker.io/library/odoo:19

USER root
# Extra Python packages for our addons go here, e.g.:
# RUN pip3 install --no-cache-dir --break-system-packages <package>
# (The OCA modules in odoo/oca-addons need nothing beyond the odoo:19 image.)

COPY --chown=odoo:odoo ./addons /mnt/extra-addons
# OCA submodules (unmodified, pinned in oca/pins.txt) and the links to the modules we use.
# COPY keeps the relative symlinks; they resolve because both folders sit side by side under /mnt.
COPY --chown=odoo:odoo ./oca /mnt/oca
COPY --chown=odoo:odoo ./oca-addons /mnt/oca-addons
COPY --chown=odoo:odoo ./config/odoo.conf /etc/odoo/odoo.conf

USER odoo
