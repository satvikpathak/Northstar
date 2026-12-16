/**
 * The landing page after the hero, in order. This list drives the render order and the section numbers. To add a
 * section: write one component that takes SectionProps and renders a <SectionFrame/>, then add it here.
 */
import type * as React from "react";
import { HowItWorks } from "./how-it-works";
import { Proof } from "./proof";
import { SeeItWork } from "./see-it-work";
import type { SectionProps, SectionSurface } from "./section-frame";
import { TryIt } from "./try-it";
import { WhatItIs } from "./what-it-is";

export interface LandingSection {
  id: string;
  label: string;
  /** Band colour; the bands alternate so every section break is obvious. */
  surface: SectionSurface;
  Component: (props: SectionProps) => React.ReactNode;
}

export const LANDING_SECTIONS: LandingSection[] = [
  { id: "about", label: "What it is", surface: "base", Component: WhatItIs },
  { id: "how", label: "How it works", surface: "muted", Component: HowItWorks },
  { id: "proof", label: "Proof", surface: "invert", Component: Proof },
  { id: "tour", label: "See it work", surface: "base", Component: SeeItWork },
  { id: "try", label: "Try it", surface: "muted", Component: TryIt },
];

export { LandingFooter } from "./footer";
export { SectionIndex } from "./section-index";
export * from "./data";
