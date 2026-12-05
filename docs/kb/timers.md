---
doc_id: timers
source: backend/src/daraji_backend/config.py (HOLD_MAX_DAYS, AUTO_CAPTURE_HOURS, TBC_EXPIRATION_MINUTES)
verified: true
---

## [timers-auto-capture] ka | 24 საათი ჩაბარების შემდეგ
keywords: 24 საათი ვადა ავტომატური საჩივარი hours timer complaint automatic
ნივთის ჩაბარების შემდეგ გაქვს 24 საათი, რომ ფოტო ატვირთო ან პრობლემა შეგვატყობინო. თუ 24 საათში საჩივარი არ შემოვიდა, თანხა ავტომატურად ჩამოიჭრება და მაღაზიას ერიცხება.

## [timers-auto-capture] en | 24 hours after delivery
After delivery you have 24 hours to upload a photo or report a problem. If no complaint arrives within 24 hours, the amount is charged automatically and goes to the shop.

## [timers-no-delivery] ka | თუ ნივთი არ მოვიდა: 7 დღე
keywords: არ მოვიდა არ ჩაბარდა მიწოდება 7 დღე not delivered never arrived days
თუ ნივთი 7 დღეში არ ჩაბარდა, ბლოკი თავისით იხსნება: დარაჯი TBC-ში გადახდას აუქმებს და თანხა ბარათზე გიბრუნდება. ამისთვის არაფრის გაკეთება არ გჭირდება.

## [timers-no-delivery] en | If the item never arrives: 7 days
If the item is not delivered within 7 days, the hold is released on its own: DARAJI cancels the payment in TBC and the money returns to your card. You do not need to do anything.

## [timers-payment-window] ka | გადახდის გვერდი 12 წუთი მოქმედებს
keywords: 12 წუთი გადახდის გვერდი ვადა გაუვიდა payment page minutes expired
TBC-ის გადახდის გვერდი 12 წუთი მოქმედებს. თუ ამ დროში ბარათის მონაცემები არ შეიყვანე, გადახდა ვადაგასულად ითვლება, თანხა არ იბლოკება და შეკვეთის თავიდან დაწყება შეგიძლია.

## [timers-payment-window] en | The payment page is valid for 12 minutes
The TBC payment page is valid for 12 minutes. If you do not enter the card details in that time, the payment expires, nothing is blocked and you can start the order again.
