import type { MetadataRoute } from "next";

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "دَفْتَر AI — DAFTER AI",
    short_name: "دفتر AI",
    description: "مشروعك يتكلم... ودفتر يفهم.",
    start_url: "/app",
    display: "standalone",
    dir: "rtl",
    lang: "ar",
    background_color: "#F8F7F2",
    theme_color: "#124C40",
    icons: [
      { src: "/icons/icon-192.png", sizes: "192x192", type: "image/png" },
      { src: "/icons/icon-512.png", sizes: "512x512", type: "image/png" },
      { src: "/icons/maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
  };
}
