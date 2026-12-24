import type { NextConfig } from "next";

const config: NextConfig = {
  output: "export",
  basePath: process.env.BASE_PATH ?? "",
  env: { NEXT_PUBLIC_BASE: process.env.BASE_PATH ?? "" },
  images: { unoptimized: true },
};

export default config;
