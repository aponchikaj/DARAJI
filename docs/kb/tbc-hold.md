---
doc_id: tbc-hold
source: CLAUDE.md (TBC Checkout); backend/src/daraji_backend/payments/tbc.py
verified: true
---

## [hold-what] ka | სად არის ჩემი ფული? რა არის თანხის დაბლოკვა (hold)
keywords: ფული თანხა ბლოკი დაბლოკვა preauth hold money where
დარაჯი ყიდვისას ფულს მაშინვე არ იხდის. TBC Checkout-ში იქმნება წინასწარი ავტორიზაცია (preAuth): თანხა შენს ბარათზე იბლოკება, მაგრამ ჯერ არ ჩამოიჭრება და მაღაზიას არ ერიცხება. ფული ბარათზე რჩება დაბლოკილ მდგომარეობაში, სანამ ნივთი არ ჩაბარდება და ფოტო-შემოწმებას არ გაივლის.

## [hold-what] en | Where is my money? What is the hold
DARAJI does not pay right away. It creates a TBC Checkout pre-authorization (preAuth): the amount is blocked on your card but not charged and not sent to the shop. The money stays blocked on your card until the item is delivered and passes the photo check.

## [hold-capture] ka | როდის ჩამოიჭრება თანხა
keywords: ჩამოჭრა ჩამოიჭრება ჩამომეჭრება ჩამოჭრილი გადახდა დასრულება completion capture charged
თანხა ჩამოიჭრება (completion) მხოლოდ ორ შემთხვევაში: როცა ნივთი ჩაბარდა და ფოტო-შემოწმებამ აჩვენა, რომ ყველაფერი რიგზეა, ან როცა ჩაბარებიდან 24 საათში საჩივარი არ შემოვიდა. გადახდის გადაწყვეტილებას იღებს Policy engine, არა ჩატის აგენტი.

## [hold-capture] en | When is the money charged
The amount is charged (completion) only in two cases: the item was delivered and the photo check found it fine, or no complaint arrived within 24 hours of delivery. The Policy engine makes the payment decision, never the chat agent.

## [hold-release] ka | როგორ მიბრუნდება დაბლოკილი თანხა
keywords: დაბრუნება ბლოკის მოხსნა გაუქმება refund release cancel money back
თუ შეკვეთა უქმდება (ნივთი დაზიანებულია, არ ჩაბარდა ან ადამიანმა ასე გადაწყვიტა), დარაჯი TBC-ში ბლოკს აუქმებს (cancel). თანხა არ ჩამოიჭრება და ბარათზე ისევ ხელმისაწვდომი ხდება; რამდენ ხანში გამოჩნდება, ბანკზეა დამოკიდებული.

## [hold-release] en | How the blocked money comes back
If the order is cancelled (damaged item, not delivered, or a human decided so), DARAJI cancels the hold in TBC. Nothing is charged and the amount becomes available on the card again; how fast it shows depends on the bank.

## [hold-partial] ka | ნაწილობრივი ჩამოჭრა ფასდაკლებით
keywords: ნაწილობრივი ნაწილი ფასდაკლება სხვაობა partial discount difference
მცირე დეფექტის დროს შეიძლება ჩამოიჭრას დაბლოკილზე ნაკლები თანხა. ჩამოჭრა ხდება შემცირებული თანხით, ხოლო სხვაობა ბარათზე ავტომატურად ბრუნდება. ჩამოჭრილი თანხა ვერასდროს აღემატება დაბლოკილს.

## [hold-partial] en | Partial charge with a discount
For a minor defect less than the blocked amount can be charged. The completion uses the reduced amount and the difference returns to the card automatically. The charged amount can never exceed the blocked amount.
