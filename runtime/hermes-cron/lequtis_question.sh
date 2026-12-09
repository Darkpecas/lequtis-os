#!/bin/bash
# LeQutis nightly question -> Alan's phone (Hermes cron, no_agent, 11:00 Europe/Dublin).
# No model: Hermes delivers this script's stdout verbatim; empty stdout sends nothing.
# 11:00 respects Alan's quiet hours (03:00-11:00, his rule of 18 Nov 2026).
# Her kernel decides the question; this only prints it. --deliver records
# which question Alan was shown, so his taps answer that one.
export LEQUTIS_ROOT=/opt/lequtis LEQUTIS_STATE=/var/lib/lequtis
cd /opt/lequtis || exit 0
exec /opt/lequtis-venv/bin/python /opt/lequtis/core/lequtis.py question --deliver
