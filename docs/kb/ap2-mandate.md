---
doc_id: ap2-mandate
source: CLAUDE.md (AP2 imitation, Policy rules); backend/src/daraji_backend/ap2/mandates.py
verified: true
---

## [mandate-what] ka | რა არის მანდატი
keywords: მანდატი ნებართვა ლიმიტი ხელმოწერა mandate permission limit sign
მანდატი შენი ხელმოწერილი ნებართვაა: მაქსიმალური თანხა, კატეგორიები და მიწოდების ბოლო ვადა. აგენტი მის გარეთ ვერ იყიდის და მანდატს ვერ აფართოებს. ყოველ ყიდვას Policy engine მანდატთან ადარებს და დარღვევისას ყიდვას უარყოფს.

## [mandate-what] en | What a mandate is
A mandate is your signed permission: maximum amount, categories and the latest delivery date. The agent cannot buy outside it and cannot widen it. The Policy engine checks every purchase against the mandate and denies it on any violation.

## [mandate-approval] ka | როდის მჭირდება ყიდვის დადასტურება
keywords: დადასტურება თანხმობა 150 ლარი ლიმიტი approval approve confirm limit
თუ შეკვეთის თანხა ავტომატური დადასტურების ლიმიტს აღემატება (ნაგულისხმევად 150 ლარი), ფასდაკლება საეჭვოა ან ქეშბექის პირობები არ სრულდება, დარაჯი ყიდვამდე შენს დადასტურებას ითხოვს. ერთ მანდატზე ერთდროულად მხოლოდ ერთი აქტიური გადახდა შეიძლება.

## [mandate-approval] en | When I must approve a purchase
If the order total is above the auto-approve limit (150 GEL by default), the discount looks suspicious or the cashback terms are not met, DARAJI asks for your approval before buying. Only one active payment is allowed per mandate at a time.

## [mandate-chain] ka | AP2 ხელმოწერების ჯაჭვი
keywords: ap2 jwt ხელმოწერა ჯაჭვი მტკიცებულება signature chain evidence
ყიდვის მტკიცებულება ხელმოწერების ჯაჭვია: შენი ღია მანდატი, მაღაზიის ხელმოწერილი checkout, აგენტის გადახდის მანდატი და ადაპტერის ქვითარი. ეს Google-ის AP2 პროტოკოლის იმიტაციაა (ჩვეულებრივი ES256 JWT, არა SD-JWT). checkout-ის ჰეშის პირველი 12 სიმბოლო TBC-ის გადახდაში იწერება, რომ გადახდა ზუსტად ამ checkout-ს დაუკავშირდეს.

## [mandate-chain] en | The AP2 signature chain
The purchase evidence is a chain of signatures: your open mandate, the shop's signed checkout, the agent's payment mandate and the adapter's receipt. It imitates Google's AP2 protocol (plain ES256 JWT, not SD-JWT). The first 12 characters of the checkout hash are written into the TBC payment so the payment is tied to exactly that checkout.
