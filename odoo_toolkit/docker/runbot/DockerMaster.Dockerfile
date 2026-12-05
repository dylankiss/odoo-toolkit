# FROM ubuntu:resolute (core)
FROM ubuntu:resolute
ARG PG_VERSION=18

# ENV LANG C.UTF-8
ENV LANG C.UTF-8

# USER root
USER root

# Install debian packages
RUN set -x ; \
    apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends apt-transport-https build-essential ca-certificates curl wget faketime file fonts-freefont-ttf fonts-noto-cjk gawk gnupg gsfonts libldap2-dev libjpeg-dev libsasl2-dev libxslt1-dev lsb-release npm ocrmypdf sed sudo unzip zstd xfonts-75dpi zip zlib1g-dev \
    && rm -rf /var/lib/apt/lists/*

# master: Setup postgresql server
ENV PG_VERSION=${PG_VERSION}

# This layer updates the repository list to get the latest postgresql updates
RUN curl -sSL https://www.postgresql.org/media/keys/ACCC4CF8.asc -o /etc/apt/trusted.gpg.d/psql_client.asc \
    && echo "deb http://apt.postgresql.org/pub/repos/apt/ `lsb_release -s -c`-pgdg main" > /etc/apt/sources.list.d/pgclient.list

RUN set -x ; \
    apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends postgresql-${PG_VERSION} postgresql-${PG_VERSION}-pgvector locales\
    && rm -rf /var/lib/apt/lists/*
RUN sed -i 's/^# *en_US.UTF-8 UTF-8$/en_US.UTF-8 UTF-8/' /etc/locale.gen && locale-gen

# Install debian packages
RUN set -x ; \
    apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends publicsuffix python3 flake8 python3-dbfread python3-dev python3-gevent python3-pip python3-setuptools python3-wheel python3-markdown python3-mock python3-phonenumbers python3-websocket python3-google-auth libpq-dev pylint python3-jwt python3-asn1crypto python3-html2text python3-suds python3-xmlsec python3-markdown2 python3-aiosmtpd python3-paramiko python3-jsonschema python3-yaml \
    && rm -rf /var/lib/apt/lists/*

# Install wkhtmltopdf with values {"wkhtmltopdf_version": "0.12.6.1-2", "wkhtmltopdf_os_release": "jammy"}
RUN curl -sSL https://github.com/wkhtmltopdf/packaging/releases/download/0.12.6.1-2/wkhtmltox_0.12.6.1-2.jammy_amd64.deb -o /tmp/wkhtml.deb \
    && apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get -y install --no-install-recommends --fix-missing -qq /tmp/wkhtml.deb \
    && rm -rf /var/lib/apt/lists/* \
    && rm /tmp/wkhtml.deb

# ENV NODE_PATH=/usr/lib/node_modules/
ENV NODE_PATH=/usr/lib/node_modules/

# ENV npm_config_prefix=/usr
ENV npm_config_prefix=/usr

# RUN npm install
RUN npm install --force -g rtlcss@3.4.0 eslint@10.12.0 @eslint/compat@2.1.1 @eslint/js@10.0.1 eslint-config-prettier@10.1.8 eslint-plugin-diff@2.1.7 eslint-plugin-prettier@4.2.5 globals@17.13.0 prettier@2.8.8 @eslint/css@2.0.0

# Install branch debian/control with latest postgresql-client with values {"odoo_branch": "master", "os_release_name": "`lsb_release -s -c`"}
# This layer updates the repository list to get the latest postgresql-client, mainly needed if the host postgresql version is higher than the default version of the docker os
# CACHE 60
ADD https://raw.githubusercontent.com/odoo/odoo/master/debian/control /tmp/control.txt
RUN apt-get update \
    && sed -n '/^Depends:/,/^[A-Z]/p' /tmp/control.txt \
        | awk '/^ [a-z]/ { gsub(/,/,"") ; gsub(" ", "") ; print $NF }' | sort -u \
        | DEBIAN_FRONTEND=noninteractive xargs apt-get install -y -qq --no-install-recommends \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# Install chrome with values {"chrome_version": "155.0.8059.84-1"}
RUN curl -sSL https://dl.google.com/linux/chrome/deb/pool/main/g/google-chrome-stable/google-chrome-stable_155.0.8059.84-1_amd64.deb -o /tmp/chrome.deb \
    && apt-get update \
    && apt-get -y install --no-install-recommends /tmp/chrome.deb \
    && rm /tmp/chrome.deb

# Install Odoo Phonenumbers noble with values {"phonenumbers_version": "resolute_latest"}
# CACHE 86400
ADD https://packages.odoo.com/pub/python3-phonenumbers_resolute_latest.deb /phonenumbers.deb
RUN set -x ; \
    apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends /phonenumbers.deb \
    && rm -rf /var/lib/apt/lists/*

# CACHE 86400
ADD https://github.com/maxmind/MaxMind-DB/raw/main/test-data/GeoIP2-City-Test.mmdb /usr/share/GeoIP/GeoLite2-City.mmdb
# CACHE 86400
ADD https://github.com/maxmind/MaxMind-DB/raw/main/test-data/GeoIP2-Country-Test.mmdb /usr/share/GeoIP/GeoLite2-Country.mmdb

# Install debian packages
RUN set -x ; \
    apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends python3-venv \
    && rm -rf /var/lib/apt/lists/*

# enable venv. Note: cannot use . /venv/main/bin/activate inside docker
RUN python3 -m venv /venv/main --system-site-packages
ENV PATH="/venv/main/bin:$PATH"

# Install pip packages
RUN python3 -m pip install --no-cache-dir pdf417gen==0.7.1 pylint==4.0.3 unidiff==0.7.3 semgrep==1.116.0 ruff==0.16.1 coverage==7.4.4 && if [ -d /venv/main ]; then chmod -R a+rwX /venv/main; fi

# Install branch requirements no user with values {"odoo_branch": "master"}
# CACHE 60
ADD https://raw.githubusercontent.com/odoo/odoo/master/requirements.txt /tmp/requirements.txt
RUN python3 -m pip install --no-cache-dir -r /tmp/requirements.txt

# Create user template
RUN groupadd -g ${USERGID} ${USERNAME} && useradd --create-home -u ${USERUID} -g ${USERNAME} -G audio,video ${USERNAME}

# Chmod virtualenv
RUN chmod 777 -R /venv/main

# ENV PYTHONHASHSEED
ENV PYTHONHASHSEED=0
ENV ODOO_RUNBOT=1

# Faketime at commit with values {"faketime_commit": "3062fb20041552727bdb810456d2f1b4001b341f"}
USER root
RUN set -x ; \
    dpkg-query -l faketime && DEBIAN_FRONTEND=noninteractive apt-get purge -y --no-install-recommends faketime libfaketime || true \
    && curl -sSL https://github.com/wolfcw/libfaketime/archive/3062fb20041552727bdb810456d2f1b4001b341f.tar.gz -o /tmp/faketime-sources.tar.gz \
    && cd /tmp \
    && tar xvf faketime-sources.tar.gz \
    && cd libfaketime-3062fb20041552727bdb810456d2f1b4001b341f \
    && make \
    && make install \
    && rm /tmp/faketime-sources.tar.gz \
    && rm -rf /tmp/libfaketime-3062fb20041552727bdb810456d2f1b4001b341f

# CACHE 600
ADD https://github.com/odoo/paper-muncher/releases/download/v0.10.0/paper-muncher_v0.10.0_resolute_amd64.deb /tmp/paper.deb
RUN set -x ; \
    apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends /tmp/paper.deb \
    && rm -rf /var/lib/apt/lists/*
ENV PATH="$PATH:/opt/paper-muncher/bin" 

# Add odools with values {"odoo_ls_version": "1.6.0"}
# CACHE 36000
ADD https://github.com/python/typeshed/archive/refs/heads/main.zip /tmp/typeshed.zip
RUN mkdir /usr/local/bin/typeshed && unzip /tmp/typeshed.zip -d /tmp/typeshed && mv /tmp/typeshed/typeshed-main/* /usr/local/bin/typeshed && chmod 775 -R /usr/local/bin/typeshed
# CACHE 3600
ADD https://github.com/odoo/odoo-ls/releases/download/1.6.0/odoo-linux-x86_64-1.6.0.tar.gz /tmp/odools.tar.gz
RUN cd /usr/local/bin && tar xvfz /tmp/odools.tar.gz && chmod 775 /usr/local/bin/odoo_ls_server && rm /tmp/odools.tar.gz

# Install debian packages
RUN set -x ; \
    apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends python3-lmdb \
    && rm -rf /var/lib/apt/lists/*

# Switch user for [Docker Master Noble]
USER ${USERNAME}
