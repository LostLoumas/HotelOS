"use client";

import { motion, useReducedMotion } from "motion/react";

/** One quiet rise as a section arrives. Content is visible without it. */
export function Reveal({ children, className }: { children: React.ReactNode; className?: string }) {
  const still = useReducedMotion();
  return (
    <motion.div
      className={className}
      initial={false}
      whileInView={still ? undefined : { y: [16, 0] }}
      viewport={{ once: true, amount: 0.15 }}
      transition={{ duration: 0.5, ease: [0.22, 1, 0.36, 1] }}
    >
      {children}
    </motion.div>
  );
}
