---
doc_id: photo-check
source: backend/src/daraji_backend/policy/settlement.py; backend/src/daraji_backend/config.py
verified: true
---

## [photo-check-how] ka | როგორ მუშაობს ფოტო-შემოწმება
keywords: ფოტო სურათი შემოწმება inspector ატვირთვა photo check upload how
ჩაბარების შემდეგ ტვირთავ ნივთის ფოტოს. Inspector (ხედვის მოდელი) ფოტოს შეკვეთას ადარებს: იგივე ნივთია, დაზიანებულია თუ არა და კარგად ჩანს თუ არა. Inspector მხოლოდ აღწერს; ფულზე გადაწყვეტილებას წესების ცხრილი და Policy engine იღებს.

## [photo-check-how] en | How the photo check works
After delivery you upload a photo of the item. The Inspector (a vision model) compares it with the order: same item, damaged or not, and clearly visible or not. The Inspector only describes; a rules table and the Policy engine decide what happens to the money.

## [photo-check-defect] ka | დაზიანებული ან სხვა ნივთი მოვიდა
keywords: დაზიანებული გატეხილი სხვა ნივთი არასწორი defect damaged broken wrong item
თუ ფოტოზე აშკარად ჩანს სერიოზული დაზიანება ან სხვა ნივთი, Inspector-ის დარწმუნებულობა მინიმუმ 0.8-ია და თანხა არ აღემატება 300 ლარს, ბლოკი ავტომატურად იხსნება და ფული გიბრუნდება. სხვა შემთხვევაში გადაწყვეტილებას ადამიანი იღებს.

## [photo-check-defect] en | Damaged or wrong item
If the photo clearly shows a major defect or a different item, the Inspector's confidence is at least 0.8 and the amount is at most 300 GEL, the hold is released automatically and the money comes back. Otherwise a human decides.

## [photo-check-minor] ka | მცირე ნაკაწრი: 15% ფასდაკლება
keywords: მცირე ნაკაწრი დეფექტი ფასდაკლება 15 minor scratch discount percent
მცირე დეფექტზე (მაგალითად, პატარა ნაკაწრზე) დარაჯი გთავაზობს 15% ფასდაკლებას: ჩამოიჭრება 15%-ით ნაკლები თანხა, ხოლო სხვაობა ბარათზე ბრუნდება.

## [photo-check-minor] en | Minor scratch: 15% off
For a minor defect (for example a small scratch) DARAJI offers a 15% discount: 15% less is charged and the difference returns to the card.

## [photo-check-unclear] ka | ფოტო ბუნდოვანია
keywords: ბუნდოვანი ცუდი ფოტო თავიდან გადაღება unclear blurry retake another photo
თუ ფოტოდან ვერ ხერხდება გადაწყვეტა, დარაჯი გთხოვს კონკრეტულ კადრს (მაგალითად, ახლოდან ან კარგ შუქზე). ეს შეიძლება მაქსიმუმ 2-ჯერ მოხდეს; ამის შემდეგ შეკვეთას ადამიანი განიხილავს.

## [photo-check-unclear] en | The photo is unclear
If the photo is not enough to decide, DARAJI asks for a specific shot (for example closer or in better light). This can happen at most 2 times; after that a human reviews the order.

## [photo-check-fraud] ka | ერთი და იგივე ფოტო ან საეჭვო საჩივარი
keywords: იგივე ფოტო თაღლითობა საეჭვო განმეორებითი duplicate same photo fraud suspicious
თუ იგივე ფოტო სხვა შეკვეთაზეც უკვე აიტვირთა, ნივთი ჯერ ჩაბარებულად არ ითვლება ან საჩივარი განმეორებითია, ავტომატური დაბრუნება გამორიცხულია და შეკვეთა ადამიანის განხილვაზე გადადის.

## [photo-check-fraud] en | Same photo twice or a suspicious complaint
If the same photo was already uploaded for another order, the item is not yet marked delivered, or the complaint is a repeat, there is no automatic refund and the order goes to human review.
