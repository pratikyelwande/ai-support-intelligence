# Bitext v1 split audit

Source SHA-256 `6f81102b0100b97b8468eb04368033a23206bf1fde9d53500d5806ec1001a434`

All 26,872 records retained. Blank fields by column (after trimming)

- flags — 0
- instruction — 0
- category — 0
- intent — 0
- response — 0

Repeated full rows beyond first occurrence — 0. Repeated raw instructions — 2237. Repeated normalized token sequences — 3005.

Raw instruction characters (min / median / max) — 6 / 48.0 / 92. Training vocabulary — 2,133 distinct normalized tokens.

21,535 groups, 2,506 with multiple rows. Largest group — 90 rows. Groups crossing splits — 0.

| Intent | Train | Validation | Test |
|---|---:|---:|---:|
| cancel_order | 698 | 150 | 150 |
| change_order | 698 | 150 | 149 |
| change_shipping_address | 681 | 146 | 146 |
| check_cancellation_fee | 665 | 143 | 142 |
| check_invoice | 700 | 150 | 150 |
| check_payment_methods | 699 | 150 | 150 |
| check_refund_policy | 698 | 150 | 149 |
| complaint | 700 | 150 | 150 |
| contact_customer_service | 700 | 150 | 150 |
| contact_human_agent | 699 | 150 | 150 |
| create_account | 698 | 150 | 149 |
| delete_account | 697 | 149 | 149 |
| delivery_options | 697 | 149 | 149 |
| delivery_period | 699 | 150 | 150 |
| edit_account | 700 | 150 | 150 |
| get_invoice | 699 | 150 | 150 |
| get_refund | 698 | 150 | 149 |
| newsletter_subscription | 699 | 150 | 150 |
| payment_issue | 699 | 150 | 150 |
| place_order | 698 | 150 | 150 |
| recover_password | 697 | 149 | 149 |
| registration_problems | 699 | 150 | 150 |
| review | 698 | 150 | 149 |
| set_up_shipping_address | 698 | 150 | 149 |
| switch_account | 700 | 150 | 150 |
| track_order | 697 | 149 | 149 |
| track_refund | 698 | 150 | 150 |
| Total | 18809 | 4035 | 4028 |
