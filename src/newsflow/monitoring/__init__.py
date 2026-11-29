"""Lab 4 monitoring: the drift loop of design 6.6, made real.

columns    — what is compared, and with which test
reference  — the reference window, built once per registered version, stored on its run
drift      — the scheduled job: reference vs the request log's current window → Pushgateway
replay     — sends held-out rows (unchanged, or with a documented shift) through /predict
retrain    — the alert-triggered action (stretch): retrain on the current window, register
             a candidate — never the champion
trigger    — the Alertmanager webhook that starts `retrain` as a Kubernetes Job
"""
