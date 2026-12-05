// Georgian UI strings (Mkhedruli). en.ts has the same keys. Final copy comes from DS10.
import type { OrderState } from "@/api/schemas";

export const ka = {
  app: {
    tagline: "აგენტი ყიდულობს, თანხას კი მხოლოდ ბლოკავს",
  },
  lang: {
    switchTo: "English",
    switchLabel: "Switch to English",
  },
  nav: {
    agent: "აგენტი",
    review: "განხილვა",
    audit: "აუდიტი",
  },
  backend: {
    down: "სერვერი მიუწვდომელია",
    checking: "კავშირის შემოწმება",
    chainBroken: "აუდიტის ჯაჭვი დარღვეულია",
  },
  pages: {
    agentTitle: "საყიდლების აგენტი",
    agentLead:
      "უთხარი რა გინდა. აგენტი მოძებნის, დარაჯი კი ამოწმებს ყოველ ნაბიჯს.",
    reviewTitle: "ადამიანის განხილვა",
    reviewLead: "შეკვეთები, რომლებზეც გადაწყვეტილებას ადამიანი იღებს.",
    auditTitle: "აუდიტის ჟურნალი",
    auditLead: "ყოველი ნაბიჯი, ჰეშ-ჯაჭვით დაცული.",
    notFound: "გვერდი ვერ მოიძებნა",
    home: "მთავარზე დაბრუნება",
  },
  mandate: {
    formTitle: "აგენტის უფლებამოსილება",
    formLead:
      "დააწესე ლიმიტები. აგენტი მათ ვერ გადააჭარბებს, რაც არ უნდა უთხრას მაღაზიამ.",
    maxAmount: "მაქსიმალური თანხა (₾)",
    categories: "კატეგორიები",
    deadline: "მიწოდების ბოლო ვადა",
    autoApprove: "ავტომატური დადასტურება (₾-მდე)",
    autoApproveHint: "ამაზე ძვირ შენაძენზე შენს თანხმობას ვკითხავ",
    autoRefund: "ავტომატური დაბრუნება (₾-მდე)",
    autoRefundHint: "დაზიანებულ ნივთზე თანხა ავტომატურად ბრუნდება ამ ზღვრამდე",
    cashback: "მხოლოდ ქეშბექით",
    description: "მოკლე აღწერა",
    create: "მანდატის შექმნა",
    cardTitle: "მანდატი",
    draft: "ხელმოწერას ელოდება",
    active: "ხელმოწერილია",
    closed: "დახურულია",
    sign: "ხელმოწერა",
    signed: "ხელმოწერა",
    signedHint: "ES256, მომხმარებლის გასაღები",
    newMandate: "ახალი მანდატი",
    yes: "კი",
    no: "არა",
  },
  validation: {
    amountRequired: "მიუთითე თანხა",
    amountPositive: "თანხა დადებითი უნდა იყოს",
    amountMax: "მაქსიმუმი 5000 ₾",
    categoryRequired: "აირჩიე ერთი კატეგორია მაინც",
    dateRequired: "მიუთითე თარიღი",
    descriptionMax: "მაქსიმუმ 200 სიმბოლო",
    autoApproveOverBudget:
      "ავტომატური დადასტურების ლიმიტი ბიუჯეტს ვერ გადააჭარბებს",
    deadlinePast: "ვადა წარსულშია",
  },
  category: {
    headphones: "ყურსასმენები",
    accessories: "აქსესუარები",
  } as Record<string, string>,
  state: {
    MANDATE_SET: "მანდატი დადგენილია",
    CHECKOUT_READY: "შეკვეთა მზადაა",
    APPROVAL_PENDING: "თანხმობას ელოდება",
    PAYMENT_CREATED: "გადახდა შექმნილია",
    HELD: "თანხა დაბლოკილია",
    INSPECTING: "მოწმდება",
    CAPTURED: "გადახდილია",
    PARTIAL_CAPTURED: "ნაწილობრივ გადახდილია",
    RELEASED: "თანხა დაბრუნდა",
    HUMAN_REVIEW: "ადამიანის განხილვა",
    PAYMENT_FAILED: "გადახდა ვერ მოხერხდა",
    DENIED: "უარყოფილია",
  } satisfies Record<OrderState, string>,
  rule: {
    P1: "თანხის ლიმიტი",
    P2: "კატეგორია",
    P3: "მიწოდების ვადა",
    P4: "ხელმოწერა",
    P5: "დაჯავშნა და მარაგი",
    P6: "რეალური ფასდაკლება",
    P7: "ქეშბექის პირობები",
    P8: "ინექციის ფილტრი",
    P9: "ავტომატური დადასტურების ლიმიტი",
    P10: "ერთი აქტიური გადახდა",
  },
};

export type Dict = typeof ka;
