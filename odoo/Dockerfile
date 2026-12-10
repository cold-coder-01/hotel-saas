FROM odoo:19

USER root
# Extra Python packages for our addons go here, e.g.:
# RUN pip3 install --no-cache-dir --break-system-packages <package>

COPY --chown=odoo:odoo ./addons /mnt/extra-addons
COPY --chown=odoo:odoo ./config/odoo.conf /etc/odoo/odoo.conf

USER odoo
