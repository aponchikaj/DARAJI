---
doc_id: cashback
source: CLAUDE.md (Policy rules P6, P7); backend/src/daraji_backend/policy/rules.py
verified: true
---

## [cashback-check] ka | ქეშბექის პირობების შემოწმება
keywords: ქეშბექი პრომო აქცია პირობები ბარათი cashback promo terms card
თუ მანდატში ქეშბექი მოითხოვე, Policy engine ამოწმებს, აკმაყოფილებს თუ არა შეკვეთა მაღაზიის პრომო-პირობებს (მინიმალური თანხა, ბარათი, კატეგორია, ვადა). თუ არ აკმაყოფილებს, ყიდვა შენს დადასტურებას საჭიროებს. პირობებს დარაჯი მაღაზიის ტიპიზებული ველებიდან კითხულობს, არა სარეკლამო ტექსტიდან.

## [cashback-check] en | Checking cashback terms
If your mandate requires cashback, the Policy engine checks that the order meets the shop's promo terms (minimum amount, card, category, validity). If it does not, the purchase needs your approval. DARAJI reads the terms from the shop's typed fields, not from the advertising text.

## [discount-check] ka | ნამდვილია თუ არა ფასდაკლება
keywords: ფასდაკლება ყალბი ნამდვილი მედიანა 30 დღე discount fake real median
დარაჯი მაღაზიის მიერ გამოცხადებულ ფასდაკლებას ადარებს ბოლო 30 დღის საშუალო (მედიანურ) ფასს. თუ გამოცხადებული და ნამდვილი ფასდაკლება 10 პუნქტზე მეტით განსხვავდება, ნამდვილ რიცხვს გაჩვენებს და ყიდვა შენს დადასტურებას საჭიროებს.

## [discount-check] en | Is the discount real
DARAJI compares the shop's claimed discount with the median price of the last 30 days. If the claimed and the real discount differ by more than 10 points, it shows you the real number and the purchase needs your approval.
