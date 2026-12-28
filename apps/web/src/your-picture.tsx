/** The picture a person shows in place of their initials. */
import { data } from "@stratum/api-client";
import { Button, Face, FileButton } from "@stratum/ui";
import { useSuspenseQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Told, useAction } from "./action.ts";
import { api, meQuery, queries } from "./data.ts";
import { Problem } from "./parts.tsx";
import { pictures } from "./person-face.tsx";

const KINDS = ["image/jpeg", "image/png", "image/webp"];
/** Larger than it is ever shown, so the server has something to work with. */
const SIDE = 512;

/** The middle of it, small, in base64. Whatever else the file holds stays on this computer. */
async function small(file: File): Promise<string> {
  const image = await createImageBitmap(file).catch(() => {
    throw new Told("This could not be read as a picture. Choose a JPEG, PNG or WebP");
  });
  const side = Math.min(image.width, image.height);
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = Math.min(side, SIDE);
  const draw = canvas.getContext("2d") as CanvasRenderingContext2D;
  draw.imageSmoothingQuality = "high";
  const [left, top] = [(image.width - side) / 2, (image.height - side) / 2];
  draw.drawImage(image, left, top, side, side, 0, 0, canvas.width, canvas.height);
  image.close();
  // Where a browser cannot write WebP, it makes a PNG
  return canvas.toDataURL("image/webp", 0.9).split(",")[1] as string;
}

export function YourPicture() {
  const { data: me } = useSuspenseQuery(meQuery);
  const { busy, problem, run } = useAction();
  const [said, setSaid] = useState("");
  const show = (picture: string | null) => {
    queries.setQueryData(meQuery.queryKey, (now) => now && { ...now, picture });
    pictures.changed(me.user.id, picture);
    setSaid(picture ? "Your picture is saved" : "Your picture is removed");
  };
  const choose = async (file: File) => {
    setSaid("");
    const body = { picture: await small(file) };
    show((await data(api.PUT("/v1/me/picture", { body }))).picture);
  };
  const remove = async () => {
    setSaid("");
    await api.DELETE("/v1/me/picture");
    show(null);
  };
  return (
    <div className="your-picture">
      <Face name={me.user.name} size={72} picture={me.picture} />
      <div className="your-picture-side">
        <div className="row">
          <FileButton
            accept={KINDS}
            isDisabled={busy}
            tip="A JPEG, PNG or WebP. It is saved as soon as you choose it"
            onPick={(file) => void run(() => choose(file))}
          >
            {me.picture ? "Change picture" : "Add a picture"}
          </FileButton>
          {me.picture && (
            <Button
              kind="quiet"
              tip="Your initials are shown again"
              isDisabled={busy}
              onPress={() => void run(remove)}
            >
              Remove picture
            </Button>
          )}
        </div>
        <p className="quiet">
          Colleagues see it beside your name, and so do clients you write to. The middle of a larger
          picture is used.
        </p>
        <p className="visually-hidden" role="status">
          {said}
        </p>
        <Problem>{problem}</Problem>
      </div>
    </div>
  );
}
