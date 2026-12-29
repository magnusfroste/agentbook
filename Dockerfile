# AgentBook: double-entry bookkeeping for agents. Python's standard library and SQLite, nothing else.
FROM python:3.13-slim-bookworm
RUN groupadd -g 10001 book && useradd -u 10001 -g book -M -d /tmp -s /usr/sbin/nologin book
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATA_DIR=/data PORT=8000 HOME=/tmp
WORKDIR /app
COPY server.py ledger.py reports.py vat_se.py sie.py tools.py page.py invoicing.py mailer.py pdf.py expenses.py expense_list.py sheet.py yearend.py words.py bank.py plans.py monthend.py approvals.py files.py archive.py k2.py ink2.py annual.py entrypoint.sh ./
COPY static ./static
COPY data ./data
RUN mkdir -p /data && chown book:book /data
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/health', timeout=4)" || exit 1
ENTRYPOINT ["/app/entrypoint.sh"]
CMD ["python", "-u", "/app/server.py"]
