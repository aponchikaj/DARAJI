import type { HTMLAttributes } from "react";

import { cn } from "@/lib/utils";

type Tag = "span" | "p" | "h1" | "h2" | "h3" | "label" | "div";

type Props = Omit<HTMLAttributes<HTMLElement>, "children"> & {
  children: string;
  as?: Tag;
};

/** Georgian text: Mkhedruli as written, lang="ka", Google Sans. */
export function Ka({ children, as: Tag = "span", className, ...rest }: Props) {
  return (
    <Tag lang="ka" className={cn(className)} {...rest}>
      {children}
    </Tag>
  );
}
