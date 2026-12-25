environment            = "prod"
domain                 = "portal-backend.avantifellows.org"
listener_rule_priority = 310
# Two, so one can fail. Raise to 3 before a day of 40,000+ students.
desired_count = 2
min_capacity  = 2
