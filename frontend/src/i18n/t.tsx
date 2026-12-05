import type { HTMLAttributes } from "react";

import { cn } from "@/lib/utils";

import { useLocale } from "./index";

type Tag = "span" | "p" | "h1" | "h2" | "h3" | "label" | "div";
type TProps = Omit<HTMLAttributes<HTMLElement>, "children"> & {
  children: string;
  as?: Tag;
};

/** UI text in the current language, marked with its lang. */
export function T({ children, as: Tag = "span", className, ...rest }: TProps) {
  const locale = useLocale();
  return (
    <Tag lang={locale} className={cn(className)} {...rest}>
      {children}
    </Tag>
  );
}
