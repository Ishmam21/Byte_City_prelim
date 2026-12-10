"""Spoken-rule corpus: natural desk phrasings for every keyword family, with the expected leaf."""
CASES = [
 ("the customer's SIM was swapped 30 minutes ago or less", ("f.mins_since_sim_swap","lte",30)),
 ("the customer's latest SIM swap was at least 5 minutes ago", ("f.mins_since_sim_swap","gte",5)),
 ("the customer's password was reset 15 minutes ago or less", ("f.mins_since_reset","lte",15)),
 ("the customer's last password reset was 15 minutes ago or less", ("f.mins_since_reset","lte",15)),
 ("the customer changed device 20 minutes ago or less", ("f.mins_since_device_change","lte",20)),
 ("the customer's latest device change was 20 minutes ago or less", ("f.mins_since_device_change","lte",20)),
 ("the customer moved the account to a new device 20 minutes ago or less", ("f.mins_since_device_change","lte",20)),
 ("the customer's last failed login was 10 minutes ago or less", ("f.mins_since_fail","lte",10)),
 ("the customer last failed to log in 10 minutes ago or less", ("f.mins_since_fail","lte",10)),
 ("the customer's last successful login was more than 120 minutes ago", ("f.mins_since_login","gt",120)),
 ("the customer last logged in successfully more than 120 minutes ago", ("f.mins_since_login","gt",120)),
 ("the account's last outgoing payment (a transfer, MFS cash-out, card payment or bill payment) was 2 minutes ago or less", ("f.mins_since_out","lte",2)),
 ("the customer added this payee as a beneficiary 10 minutes ago or less", ("counterparty.mins_since_beneficiary_add","lte",10)),
 ("this payee was saved as a beneficiary by the customer less than 30 minutes ago", ("counterparty.mins_since_beneficiary_add","lt",30)),
 ("the customer has failed to log in 3 or more times in the 30 minutes before this event", ("f.failed_logins_30m","gte",3)),
 ("there were at least 3 failed logins by this customer in the 60 minutes before this event", ("f.failed_logins_60m","gte",3)),
 ("the customer has failed to log in 2 or more times in the 25 minutes before this event", ("f.failed_25m","gte",2)),
 ("the customer has failed to log in 2 or more times in the 50 minutes before this event", ("unsupported","gte",2)),
 ("this device has seen 4 or more failed logins in the 30 minutes before this event", ("f.dev_fail_30m","gte",4)),
 ("the account has sent 3 or more outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 60 minutes before this one", ("f.out_cnt_60m","gte",3)),
 ("this account made at least 2 outgoing payments (a transfer, MFS cash-out, card payment or bill payment) in the 15 minutes before this one", ("f.out_count_15m","gte",2)),
 ("the account's outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 30 minutes before this one add up to 40000 Taka or more", ("f.out_sum_30m","gte",40000)),
 ("the total of the account's outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 30 minutes before this one, counting this one, is 40000 Taka or more", ("f.out_sum_30m_inc","gte",40000)),
 ("the total sent from this account in outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 90 minutes before this one is more than 100000 Taka", ("f.out_sum_90m","gt",100000)),
 ("the account has sent 20000 Taka or more to payees it had never paid before in transfers in the 90 minutes before this one", ("f.out_new_sum_90m","gte",20000)),
 ("the card has made 5 or more card payments in the 10 minutes before this one", ("f.card_count_10m","gte",5)),
 ("the same card was used for at least 3 card payments in the 5 minutes before this one", ("f.card_cnt_5m","gte",3)),
 ("the card made 4 or more card payments in the 15 minutes before this one", ("f.card_txn_15m","gte",4)),
 ("the card made 4 or more card payments in the 30 minutes before this one", ("f.card_30m","gte",4)),
 ("the card has made 3 or more card payments of 100 Taka or less in the 10 minutes before this one", ("f.small_card_10m","gte",3)),
 ("the largest card payment on this card in the 30 minutes before this one was less than 200 Taka", ("f.card_max_30m","lt",200)),
 ("the largest card payment on this card in the 120 minutes before this one, counting this one, is 5000 Taka or more", ("f.card_max_120m","gte",5000)),
 ("the account has made 2 or more MFS cash-outs in the 10 minutes before this one", ("f.cashouts_10m","gte",2)),
 ("the customer has made 3 or more MFS cash-outs in the 60 minutes before this one", ("f.cash_count_60m","gte",3)),
 ("the largest MFS cash-out from this account in the 45 minutes before this one was 20000 Taka or more", ("f.cash_max_45m","gte",20000)),
 ("the largest transfer from this account in the 60 minutes before this one was 20000 Taka or more", ("f.tr_max_60m","gte",20000)),
 ("the account has cashed out through 3 or more different MFS agents in the 90 minutes before this one, counting this one", ("f.agents_90m","gte",3)),
 ("the account has paid 3 or more bills in the 20 minutes before this one", ("f.bills_20m","gte",3)),
 ("the account made 3 or more bill payments in the 20 minutes before this one", ("f.bills_20m","gte",3)),
 ("this payee has received transfers from 3 or more different accounts in the 30 minutes before this one, counting this one", ("f.cp_senders_30m","gte",3)),
 ("this payee has received transfers from 3 or more different accounts in the 15 minutes before this one, counting this one", ("f.senders_15m","gte",3)),
 ("this payee has received transfers from 3 or more different accounts in the 60 minutes before this one, counting this one", ("f.senders_to_cp_60m","gte",3)),
 ("this payee has received transfers from 3 or more different accounts in the 60 minutes before this one", ("f.payers_60m","gte",3)),
 ("the customer has logged in from 3 or more different devices in the 60 minutes before this one", ("f.devices_60m","gte",3)),
 ("this device was used by 2 or more different customers for logins or transfers in the 60 minutes before this one", ("f.dev_people_60m","gte",2)),
 ("this device has made 2 or more transfers or MFS cash-outs of 10000 Taka or more in the 60 minutes before this one", ("f.dev_big_60m","gte",2)),
 ("the customer's transfers or logins in the 60 minutes before this one add up to 50000 Taka or more", ("f.cust_amt_60m","gte",50000)),
 ('the memo of the account\'s latest earlier transfer contains any of these, ignoring case: "loan", "bonus"', ("f.last_memo","contains_any",["loan","bonus"])),
 ('the memo of the account\'s last transfer or MFS cash-out contains any of these, ignoring case: "loan"', ("f.last_out_memo","contains_any",["loan"])),
 ('the customer\'s last password reset was done by "CALL_CENTER"', ("f.last_reset_method","eq","CALL_CENTER")),
 ('the method of the customer\'s latest password reset is one of these: "CALL_CENTER", "SMS_OTP"', ("f.last_reset_method","in",["CALL_CENTER","SMS_OTP"])),
 ("it's a transfer to a payee they have never paid before", ("counterparty.is_new","eq",True)),
 ("the payee is new to this customer", ("counterparty.is_new","eq",True)),
 ("the payee has been confirmed as a fraudster by the bank's analysts", ("counterparty.confirmed_fraud","eq",True)),
 ("the customer first paid this payee 7 days ago or less", ("counterparty.first_seen_days","lte",7)),
 ("the payment was not made from the customer's home city", ("txn.geo_is_home","eq",False)),
 ("the place it was made from is the customer's usual city", ("txn.geo_is_home","eq",True)),
 ("the amount is 300 percent of the customer's monthly average or more", ("txn.amount_pct_of_monthly_avg","gte",300)),
 ("the hour on the Dhaka clock is less than 5", ("txn.hour","lt",5)),
 ("it happened at an hour of 23 or more", ("txn.hour","gte",23)),
 ("the balance the customer could still spend is less than 1000 Taka", ("account.balance","lt",1000)),
 ("the amount is 50000 Taka or more", ("event.amount","gte",50000)),
 ("it was sent by RTGS", ("event.rail","eq","RTGS")),
 ("the customer is elderly", ("event.customer.segment","eq","ELDERLY")),
 ("it comes from an elderly customer", ("event.customer.segment","eq","ELDERLY")),
 ("the customer is aged 60 or more", ("event.customer.age_band","eq","60+")),
 ("the customer was last active 180 days ago or more", ("event.customer.last_active_days","gte",180)),
 ("the customer had not been active for 180 days or more before tonight", ("event.customer.last_active_days","gte",180)),
 ("the account was opened less than 30 days ago", ("event.customer.account_age_days","lt",30)),
 ('the merchant\'s country is none of these: "BD"', ("event.merchant.country","not_in",["BD"])),
 ('the merchant sells one of these: "GIFT_CARD", "CRYPTO"', ("event.merchant.category","in",["GIFT_CARD","CRYPTO"])),
 ("the card was used online", ("event.entry_mode","eq","ONLINE")),
 ('the bill is for "ELECTRICITY"', ("event.biller_category","eq","ELECTRICITY")),
 ('the memo contains any of these, ignoring case: "urgent", "\u099c\u09b0\u09c1\u09b0\u09bf"', ("event.memo","contains_any",["urgent","\u099c\u09b0\u09c1\u09b0\u09bf"])),
 ("the memo is missing or null", ("event.memo","is_missing",None)),
 ("whether the payee is new equals the number 1", ("counterparty.is_new","eq",1)),
 ("the customer's risk score is 80 or more", ("unsupported","gte",80)),
 ('the payee\'s bank is something other than "Eastern Bank"', ("event.counterparty.bank","neq","Eastern Bank")),
 ('the place where it was made is not equal to "Dhaka"', ("event.geo","neq","Dhaka")),
 ('the new device from the customer\'s latest device change is not equal to "D-1"', ("f.new_device","neq","D-1")),
 ("it is an MFS cash-out", ("event.type","eq","MFS_CASHOUT")),
]

# Regressions found by the adversarial tester (round 1).
ROUND1 = [
 ('If any one of these: the memo contains any of these, ignoring case: "gift", "prize"; the payee\'s name is missing or null; or the amount is 7000 Taka or less, hold it as a social engineering scam and keep checking the rest.',
  {"any":[{"fact":"event.memo","op":"contains_any","value":["gift","prize"]},{"fact":"event.counterparty.name","op":"is_missing","value":None},{"fact":"event.amount","op":"lte","value":7000}]}),
 ("If what the customer could still spend from the account just before this event is no more than -100, decline it with no fraud reason and don't check any further rules.",
  {"fact":"account.balance","op":"lte","value":-100}),
 ("If the total amount of transfers to payees this account had never paid before, in the 90 minutes before this one, is 50000 Taka or more, decline it as a social engineering scam and keep checking the rest.",
  {"fact":"f.out_new_sum_90m","op":"gte","value":50000}),
 ("If the customer's segment is something other than students, hold it with no fraud reason and keep checking the rest.",
  {"fact":"event.customer.segment","op":"neq","value":"STUDENT"}),
]

if __name__ == "__main__":
    from app.parser import condition
    bad = 0
    for words, (f, op, v) in CASES:
        want = dict(fact=f, op=op, value=v)
        try:
            got = condition("If " + words + ", then hold it for the analysts as mule activity and keep checking the rest.")
        except Exception as exc:
            got = f"ERROR {exc!r}"
        if got != want:
            bad += 1
            print("FAIL", words, "\n   want", want, "\n   got ", got)
    print(f"{len(CASES) - bad}/{len(CASES)} passed")

# Regressions found by the adversarial tester (round 2).
ROUND2 = [
 ("If the customer's age band is one of these: aged 18 to 25, aged 60 or more, hold it as a social engineering scam and keep checking the rest.",
  {"fact": "event.customer.age_band", "op": "in", "value": ["18-25", "60+"]}),
 ("If whether the bank's analysts have confirmed this payee as a fraudster is false, approve it with no fraud reason and keep checking the rest.",
  {"fact": "counterparty.confirmed_fraud", "op": "eq", "value": False}),
 ("Approve it with no fraud reason and keep checking the rest when the customer's segment is expatriate families.",
  {"fact": "event.customer.segment", "op": "eq", "value": "EXPAT_FAMILY"}),
 ('If the device before the change is something other than "D-77", hold it as an account takeover and keep checking the rest.',
  {"fact": "event.old_device_id", "op": "neq", "value": "D-77"}),
 ('If the saved payee\'s bank is none of these: "DBBL", hold it with no fraud reason and keep checking the rest.',
  {"fact": "event.beneficiary.bank", "op": "not_in", "value": ["DBBL"]}),
 ("If the event type is analyst verdict and the seq of the earlier event the verdict is about is 12, approve it with no fraud reason and keep checking the rest.",
  {"all": [{"fact": "event.type", "op": "eq", "value": "ANALYST_VERDICT"}, {"fact": "event.ref_seq", "op": "eq", "value": 12}]}),
]

# Regressions found by the adversarial tester (round 3): wording outside 1.7, accepted defensively.
ROUND3 = [
 ('If the memo contains "customs", "parcel" or "police", and on top of that the payee is new, then decline it as social engineering, freeze the account, and don\'t check any further rules.',
  {"all": [{"fact": "event.memo", "op": "contains_any", "value": ["customs", "parcel", "police"]}, {"fact": "counterparty.is_new", "op": "eq", "value": True}]}),
 ('Hold it as card testing when this card has made at least 4 card payments in the 10 minutes before this one and the merchant\'s country is not "BD". Keep checking the rest.',
  {"all": [{"fact": "f.card_count_10m", "op": "gte", "value": 4}, {"fact": "event.merchant.country", "op": "neq", "value": "BD"}]}),
]
