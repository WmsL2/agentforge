# Synthetic refund policy

Policy version: refund-policy-v1

This policy applies to the isolated synthetic customer support demo. A paid or
fulfilled order may qualify for a full refund of one captured payment. The
payment must belong to that order and customer in the demo workspace. It must
be in CNY and its positive integer amount in minor units must be no greater
than the order total. A payment with a committed refund is ineligible. There is
no payment-age restriction.

A prepared request expires 15 minutes after creation according to the database
UTC clock. The amount, currency, payment, order and execution binding remain
fixed. General workflow approval can continue a run. Execution of a refund
requires a separate business authorization.
