/**
 * The landing page after the hero, in order. This list drives the render order and the section numbers. To add a
 * section: write one component that takes SectionProps and renders a <SectionFrame/>, then add it here.
 */
import type * as React from "react";
import { HowItWorks } from "./how-it-works";
import { Proof } from "./proof";
import type { SectionProps } from "./section-frame";
import { TryIt } from "./try-it";
import { WhatItIs } from "./what-it-is";

export interface LandingSection {
  id: string;
  label: string;
  Component: (props: SectionProps) => React.ReactNode;
}

export const LANDING_SECTIONS: LandingSection[] = [
  { id: "about", label: "What it is", Component: WhatItIs },
  { id: "how", label: "How it works", Component: HowItWorks },
  { id: "proof", label: "Proof", Component: Proof },
  { id: "try", label: "Try it", Component: TryIt },
];

export { LandingFooter } from "./footer";
export * from "./data";
