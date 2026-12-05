// Every UI string in Mkhedruli; render with <Ka> (lang="ka" -> Google Sans). Final copy comes from DS10.
import type { OrderState } from "@/api/schemas";

export const S = {
  app: {
    name: "დარაჯი",
    tagline: "აგენტი ყიდულობს, თანხას კი მხოლოდ ბლოკავს",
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
} as const;
