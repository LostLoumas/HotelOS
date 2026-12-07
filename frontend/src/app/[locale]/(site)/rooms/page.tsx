import { getTranslations } from "next-intl/server";
import { RoomCard } from "@/components/site/room-card";
import { SearchForm } from "@/components/site/search-form";
import { getRooms, getSite } from "@/lib/site";

export async function generateMetadata() {
  const t = await getTranslations("site.home");
  return { title: t("rooms") };
}

export default async function Rooms() {
  const site = await getSite();
  if (!site) return null;
  const rooms = await getRooms();
  const t = await getTranslations("site.room");
  const home = await getTranslations("site.home");
  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-14 px-5 pt-12">
      <h1 className="text-5xl">{home("rooms")}</h1>
      <SearchForm today={site.today} open={site.booking_open} />
      {rooms.length === 0 && <p className="text-muted">{t("none")}</p>}
      {rooms.map((room, index) => (
        <RoomCard key={room.id} room={room} flip={index % 2 === 1} />
      ))}
    </div>
  );
}
