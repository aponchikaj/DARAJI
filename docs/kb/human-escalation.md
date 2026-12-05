---
doc_id: human-escalation
source: CLAUDE.md (Settlement, human console); backend/src/daraji_backend/orchestrator/service.py
verified: true
---

## [human-review-when] ka | როდის ერთვება ადამიანი
keywords: ადამიანი ოპერატორი კონსოლი დახმარება დავა human operator escalate dispute help
ადამიანი ერთვება, როცა ფოტო 2 მცდელობის შემდეგაც ბუნდოვანია, ჩანს თაღლითობის სიგნალი, თანხა ავტომატური დაბრუნების ლიმიტს აღემატება ან შენ თავად ითხოვ განხილვას. სანამ ადამიანი გადაწყვეტს, თანხა დაბლოკილი რჩება.

## [human-review-when] en | When a human steps in
A human steps in when the photo is still unclear after 2 tries, a fraud signal shows up, the amount is above the automatic refund limit, or you ask for a review yourself. Until the human decides, the money stays blocked.

## [human-console] ka | ადამიანის კონსოლი და აუდიტი
keywords: კონსოლი აუდიტი ჟურნალი გადაწყვეტილება console audit log decision
ადამიანის კონსოლში ოპერატორი ირჩევს სრულ ჩამოჭრას, ნაწილობრივ ჩამოჭრას ან ბლოკის მოხსნას. ეს გადაწყვეტილებაც იმავე Policy engine-ზე გადის და აუდიტის ჟურნალში იწერება ავტორით human. ჟურნალიდან ჩანაწერის წაშლა ან შეცვლა შეუძლებელია.

## [human-console] en | The human console and the audit log
In the human console an operator chooses a full charge, a partial charge or releasing the hold. That decision also goes through the same Policy engine and is written to the audit log with actor human. Audit entries cannot be deleted or changed.
