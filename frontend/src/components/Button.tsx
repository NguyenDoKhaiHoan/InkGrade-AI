import type { ButtonHTMLAttributes, Ref } from "react";

export type ButtonVariant = "primary" | "outline" | "soft" | "ink" | "onPen" | "ghost";

const BASE =
  "inline-flex min-h-11 items-center justify-center gap-2 rounded-[14px] px-[18px] text-center font-bold no-underline disabled:cursor-not-allowed";

const VARIANTS: Record<ButtonVariant, string> = {
  primary: "bg-pen font-extrabold text-white hover:bg-pen-dark hover:text-white disabled:bg-pen-soft disabled:text-pen-deep",
  outline: "border-[1.5px] border-line bg-white text-ink hover:border-edge hover:bg-tint-2 hover:text-ink disabled:opacity-60",
  soft: "border-[1.5px] border-line bg-white font-semibold text-ink hover:border-edge hover:bg-tint-2 disabled:opacity-60",
  ink: "bg-ink text-white hover:bg-black hover:text-white disabled:opacity-60",
  onPen: "border-2 border-white bg-transparent text-white hover:bg-white/10 hover:text-white disabled:opacity-60",
  ghost: "px-2 font-semibold underline underline-offset-4 hover:text-pen disabled:opacity-60",
};

export function buttonClass(variant: ButtonVariant = "outline", extra = ""): string {
  return `${BASE} ${VARIANTS[variant]} ${extra}`;
}

type Props = ButtonHTMLAttributes<HTMLButtonElement> & { variant?: ButtonVariant; ref?: Ref<HTMLButtonElement> };

export function Button({ variant = "outline", className = "", type = "button", ...rest }: Props) {
  return <button type={type} className={buttonClass(variant, className)} {...rest} />;
}
