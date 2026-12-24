import "@fontsource-variable/anek-latin/standard.css";
import "@fontsource-variable/anek-devanagari/index.css";
import "@xyflow/react/dist/style.css";
import "./globals.css";

import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";

export const metadata: Metadata = {
  title: "Niyukti",
  description: "Watch an operations agent settle a case, and see how it earns the right to act alone.",
  authors: [{ name: "Lakshay Sharma", url: "https://github.com/lakshaysharmaug22-crypto" }],
};

export const viewport: Viewport = { themeColor: [{ color: "#e8edf3" }] };

// Sets the look before the first paint, so a dark reader never sees a white flash.
const early = `try{var t=localStorage.getItem("look");if(t)document.documentElement.dataset.look=t}catch(e){}`;

export default function Layout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body>
        <script dangerouslySetInnerHTML={{ __html: early }} />
        {children}
      </body>
    </html>
  );
}
