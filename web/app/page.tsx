import Image from "next/image";
import CafeMap from "@/app/components/CafeMap";

export default function Home() {
  return (
    <main className="flex h-dvh flex-col bg-[#f5f4f2]">
      <header className="flex items-center gap-3 border-b border-[#e4ded3] px-4 py-2">
        <Image
          src="/cafelingo_icon.png"
          alt=""
          width={56}
          height={56}
          className="h-14 w-14"
          priority
        />
        <div>
          <h1 className="font-display text-2xl leading-none text-[#7f2503]">Cafélingo</h1>
          <p className="text-xs text-[#8a7566]">Find your next cafe in Jabodetabek</p>
        </div>
      </header>
      <CafeMap />
    </main>
  );
}
