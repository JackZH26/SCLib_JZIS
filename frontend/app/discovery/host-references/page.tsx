import { permanentRedirect } from "next/navigation";

/** Retire the previous public Discovery workspace; preserve existing bookmarks. */
export default function RetiredDiscoveryPage() {
  permanentRedirect("/discovery");
}
