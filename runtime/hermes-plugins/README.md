# Hermes add-ons for LeQutis

Hermes keeps time and carries messages; her kernel does the work and keeps the
record (Route 1).

## Nightly question on Alan's phone (step 1 of the bot team plan)

1. **03:00 UTC.** `lequtis-nightly.timer` runs her self-check and writes
   `/var/lib/lequtis/nightly/<date>.json`, with at most one question.
2. **11:00 Europe/Dublin.** A Hermes cron job (`no_agent`, no model) runs
   `runtime/hermes-cron/lequtis_question.sh`. It prints today's question, or
   nothing, and Hermes sends the output to Alan's Telegram. Nothing is sent
   when she has no question. It also records which question Alan was shown
   (`nightly/delivered.json` plus a `nightly.question_delivered` event).
3. **Alan taps** `/lq_yes`, `/lq_no` or `/lq_later`. The `lequtis-approval`
   plugin checks it is really Alan (allowlisted, his own direct chat, not a
   bot, not relayed), then runs `lequtis.py answer-open`. That stores the
   answer as an `alan_answer` memory plus an `alan.answer` event.
4. **Next night**, her review reads the answer: no means not again for 30
   days, later lowers it, and yes keeps it at the top until it is resolved.

A tap always answers the question Alan was shown, never a newer one he has
not seen yet. `/lq_question` shows the open question again, and from then on
taps answer that one. A question can be answered on its own day and the next;
older ones, or one whose report changed after delivery, are refused. Taps are
handled one at a time, so a double tap stores one answer.

### Install (on the server, after the pull request is merged and deployed)

```bash
# 1. Plugin (back up the live copy first)
cp -a /root/.hermes/plugins/lequtis-approval /root/lequtis-approval.bak-$(date +%Y%m%d%H%M)
install -m 600 runtime/hermes-plugins/lequtis-approval/__init__.py /root/.hermes/plugins/lequtis-approval/__init__.py
install -m 600 runtime/hermes-plugins/lequtis-approval/plugin.yaml /root/.hermes/plugins/lequtis-approval/plugin.yaml

# 2. Delivery script
install -m 700 runtime/hermes-cron/lequtis_question.sh /root/.hermes/scripts/lequtis_question.sh

# 3. Restart the Hermes gateway so it loads the new commands, then add the
#    11:00 job (no_agent, script lequtis_question.sh, deliver to Alan's
#    Telegram DM, timezone Europe/Dublin).
```

Rollback: copy the backup folder back, remove the cron job, restart the
gateway.
