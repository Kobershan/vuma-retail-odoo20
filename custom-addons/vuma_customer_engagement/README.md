# Vuma Customer Engagement

This module adds the customer-document, communication, damage-uplift and
appointment workflows on top of Vuma Retail Operations.

## Digital forms

* **Customer Forms** (menu under Vuma) hold each completed form. Two form
  templates ship with the module: *Credit Application* and *Acknowledgement of
  Debt*. Templates are versioned; changing a template creates a new version
  without altering signed history.
* A form is created for a customer, completed, validated and signed through its
  secure link (`/vuma/forms/<id>/sign?access_token=...`). The link can be
  emailed from the form using **Email Signing Link**.
* Signing computes a SHA-256 hash over the template version, customer, form
  data, declaration, signer and the previous revision's hash. The signed PDF is
  stored as an attachment on the customer profile and replicated to the local
  server under `<data_dir>/vuma_documents/customer_<id>/form_<id>/`. Set
  `vuma_engagement.local_storage_path` to use another local/NAS path.
* **Create Amendment (Re-sign)** creates a new draft revision. The previous
  signed revision stays in force until the amendment is signed by the customer;
  then it is marked superseded. A new signature is always required and the old
  signature is never copied. Signed revisions cannot be edited.

## Document delivery

Every email/WhatsApp send is recorded in **Customer Document Deliveries**:

* Invoices and credit notes are queued for email when posted.
* Signed PODs are queued for email when captured; the existing POD email button
  uses the same log.
* Statements dispatch through email and, when verified, WhatsApp. The customer
  record shows **Statement Delivery = Sent** once a channel accepts it. Provider
  receipts later move a WhatsApp dispatch to Delivered/Read, or Failed.
* Email To is the customer account email (or first available contact), CC is
  every contact under the customer with **Receives Customer Documents** ticked
  plus the **Account Representative**. Contacts not receiving financial
  documents can be unticked individually. Duplicate addresses are removed.
* Queued sends run every 10 minutes through *Vuma: send queued customer
  documents*; failures can be retried from the delivery form.

### WhatsApp verification and provider setup

Saving a WhatsApp number only normalises it to E.164. It is **not** marked
verified by a successful send. The office uses **Send WhatsApp Verification
Code**; the customer receives a one-time code and the number stays *Pending*
until the code is confirmed (office button, inbound webhook reply, or model
call). A changed number resets to *Unverified*. STOP/UNSUBSCRIBE marks it
*Opted Out*. Statements only use *Verified* numbers.

Configure these system parameters (Settings > Technical > System Parameters):

| Parameter | Purpose |
|---|---|
| `vuma_engagement.whatsapp_enabled` | `1` to enable sending |
| `vuma_engagement.whatsapp_token` | Meta Cloud API bearer token |
| `vuma_engagement.whatsapp_phone_number_id` | Sender phone number ID |
| `vuma_engagement.whatsapp_version` | Graph API version, default `v20.0` |
| `vuma_engagement.whatsapp_template` | Approved utility template with body `{{1}}` = customer, `{{2}}` = secure link |
| `vuma_engagement.whatsapp_verify_template` | Approved authentication template with body `{{1}}` = code |
| `vuma_engagement.whatsapp_language` | Template language code, default `en` |
| `vuma_engagement.whatsapp_app_secret` | Meta app secret for webhook signature checks |
| `vuma_engagement.whatsapp_verify_token` | Webhook GET verification token |
| `vuma_engagement.auto_send` | `0` disables automatic invoice/credit/POD queueing |
| `vuma_engagement.local_storage_path` | Local/NAS document replica root |

Webhook URL: `/vuma/whatsapp/webhook`. It validates `X-Hub-Signature-256`,
updates delivery statuses, confirms pending numbers when a code arrives and
records opt-outs. Without provider credentials, the dispatch is marked
*Blocked* and never falsely marked sent.

## Damaged goods and upliftments

* Representatives and drivers create **Damaged Goods** reports (also available
  to the field PWA at `POST /vuma/field/damage` with JSON photos). A report
  needs at least one damaged item and at least one photo before submission or
  approval. Photos can be taken from the Odoo mobile/tablet form or sent as
  base64 through the field endpoint.
* Approving a report creates an **Upliftment**. A driver is assigned and a
  collection slot set; collection requires a photo of the collected goods and a
  signature. The warehouse then marks the goods received. The report keeps the
  original photos, hashes and audit trail.

## Appointments

* Customer visits and supplier bookings live on the standard Odoo calendar as
  `calendar.event` records with an appointment type, customer/supplier,
  representative and purpose.
* Overlapping bookings for the same representative or supplier are rejected.
* Check in/out records timestamps and optional coordinates; **Time On Site** is
  calculated automatically. The customer profile shows visits in the last 90
  days, last visit and average interval between visits. The **Appointments**
  list gives the back office planned vs actual duration and visit status.
* Suppliers can book using the link from **Open Supplier Booking Link** on their
  partner record (`/vuma/supplier/<id>/book?access_token=...`). The booking is
  immediately on the internal calendar. Times entered on the public page are
  treated as UTC.
