import { useEffect, useRef, useState } from "react";
import type { ChangeEvent, FormEvent } from "react";
import { api, ApiError } from "../api";
import { useI18n } from "../i18n";
import { shrinkImage } from "../lib/shrinkImage";
import type { Category, Item } from "../types";
import Avatar from "./Avatar";
import { TrashIcon } from "./icons";
import Modal from "./Modal";

interface Props {
  item: Item | null; // null = create
  categories: Category[];
  onClose: () => void;
  /** `warning` is set when the item was saved but its photo could not be sent. */
  onSaved: (item: Item, warning?: string) => void;
  onCategoryAdded: (category: Category) => void;
}

export default function ItemFormModal({
  item,
  categories,
  onClose,
  onSaved,
  onCategoryAdded,
}: Props) {
  const { t } = useI18n();
  const options = categories.flatMap((c) =>
    c.subcategories.map((s) => ({
      id: s.id,
      label: s.name === c.name ? c.name : `${c.name} › ${s.name}`,
    })),
  );

  const [name, setName] = useState(item?.name ?? "");
  const [description, setDescription] = useState(item?.description ?? "");
  const [price, setPrice] = useState(item ? String(item.price) : "");
  const [subId, setSubId] = useState<number | "">(item?.subcategory_id ?? options[0]?.id ?? "");
  const [newCategory, setNewCategory] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  // Photo: a freshly picked file (already shrunk), a pasted link, or "remove".
  const fileInput = useRef<HTMLInputElement>(null);
  const [photo, setPhoto] = useState<Blob | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [removePhoto, setRemovePhoto] = useState(false);
  const [link, setLink] = useState("");

  useEffect(() => {
    if (!photo) return setPreview(null);
    const url = URL.createObjectURL(photo);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [photo]);

  const currentPhoto = removePhoto ? null : (preview ?? item?.image_thumb_url ?? null);
  const external = !!item && !!item.image_url && !item.image_hosted && !photo && !removePhoto;

  async function pickPhoto(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = ""; // allow picking the same file again
    if (!file) return;
    setPhoto(await shrinkImage(file));
    setRemovePhoto(false);
    setLink("");
  }

  async function addCategory() {
    const label = newCategory.trim();
    if (!label) return;
    try {
      const { category } = await api.addCategory(label);
      onCategoryAdded(category);
      setSubId(category.subcategories[0]?.id ?? "");
      setNewCategory("");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t("networkError"));
    }
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    const numericPrice = Number(price);
    if (!name.trim()) return setError(t("nameRequired"));
    if (price === "" || !Number.isFinite(numericPrice) || numericPrice < 0)
      return setError(t("priceInvalid"));
    if (subId === "") return setError(t("categoryRequired"));

    setBusy(true);
    setError("");
    try {
      const payload: Parameters<typeof api.addItem>[0] = {
        name: name.trim(),
        description,
        price: numericPrice,
        subcategory_id: subId,
      };
      // A pasted link is copied onto our storage by the server (no external dependency).
      if (!photo && link.trim()) payload.image_url = link.trim();
      else if (!photo && removePhoto && item?.image_url) payload.image_url = "";

      const res = item ? await api.updateItem(item.id, payload) : await api.addItem(payload);

      if (photo) {
        try {
          const uploaded = await api.uploadImage(res.item.id, photo);
          return onSaved(uploaded.item);
        } catch {
          // The product itself is saved; only the photo failed. Say so, don't lose the rest.
          return onSaved(res.item, t("photoFailed"));
        }
      }
      onSaved(res.item);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t("networkError"));
      setBusy(false);
    }
  }

  const field = "field";

  return (
    <Modal title={item ? t("editItem") : t("addItem")} onClose={onClose}>
      <form onSubmit={submit} className="flex flex-col gap-3">
        {/* Photo */}
        <div className="flex items-center gap-3 rounded-2xl bg-stone-50 p-3">
          <Avatar name={name || "?"} src={currentPhoto} size={72} />
          <div className="flex min-w-0 flex-1 flex-col items-start gap-1.5">
            <input
              ref={fileInput}
              type="file"
              accept="image/*"
              onChange={pickPhoto}
              className="hidden"
              aria-label={t("photo")}
            />
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={() => fileInput.current?.click()}
                className="btn-soft px-3.5 py-2 text-sm"
              >
                {currentPhoto ? t("changePhoto") : t("choosePhoto")}
              </button>
              {currentPhoto && (
                <button
                  type="button"
                  onClick={() => {
                    setPhoto(null);
                    setRemovePhoto(true);
                  }}
                  className="btn-danger px-3 py-2 text-sm"
                  aria-label={t("removePhoto")}
                  title={t("removePhoto")}
                >
                  <TrashIcon width={16} height={16} />
                </button>
              )}
            </div>
            {!currentPhoto && <span className="text-xs text-ink-soft">{t("photoNone")}</span>}
          </div>
        </div>
        {external && (
          <p className="rounded-xl bg-saffron-50 px-3 py-2.5 text-sm font-semibold text-saffron-700">
            {t("externalWarning")}
          </p>
        )}

        <label className="flex flex-col gap-1.5 text-sm font-semibold">
          {t("name")}
          <input value={name} onChange={(e) => setName(e.target.value)} className={field} />
        </label>
        <label className="flex flex-col gap-1.5 text-sm font-semibold">
          {t("price")} ({t("currency")})
          <input
            type="number"
            inputMode="decimal"
            min="0"
            step="0.5"
            value={price}
            onChange={(e) => setPrice(e.target.value)}
            className={field}
            dir="ltr"
          />
        </label>
        <label className="flex flex-col gap-1.5 text-sm font-semibold">
          {t("category")}
          <select
            value={subId}
            onChange={(e) => setSubId(e.target.value ? Number(e.target.value) : "")}
            className={field}
          >
            {options.length === 0 && <option value="" />}
            {options.map((o) => (
              <option key={o.id} value={o.id}>
                {o.label}
              </option>
            ))}
          </select>
        </label>
        <div className="flex gap-2">
          <input
            value={newCategory}
            onChange={(e) => setNewCategory(e.target.value)}
            placeholder={t("newCategory")}
            className="field min-w-0 flex-1"
          />
          <button
            type="button"
            onClick={addCategory}
            disabled={!newCategory.trim()}
            className="btn-soft shrink-0 px-4"
          >
            {t("addCategory")}
          </button>
        </div>
        <label className="flex flex-col gap-1.5 text-sm font-semibold">
          {t("description")}
          <textarea
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            rows={2}
            className="field py-2"
          />
        </label>

        {!photo && (
          <label className="flex flex-col gap-1.5 text-sm font-semibold">
            {t("pasteLink")}
            <input
              value={link}
              onChange={(e) => {
                setLink(e.target.value);
                if (e.target.value) setRemovePhoto(false);
              }}
              placeholder="https://"
              inputMode="url"
              className={field}
              dir="ltr"
            />
            {link.trim() && (
              <span className="text-xs font-normal text-ink-soft">{t("linkHint")}</span>
            )}
          </label>
        )}

        {error && (
          <p role="alert" className="rounded-xl bg-red-50 px-3 py-2.5 text-sm font-semibold text-red-700">
            {error}
          </p>
        )}
        <div className="flex gap-2">
          <button disabled={busy} className="btn-primary flex-1 py-3">
            {t("save")}
          </button>
          <button type="button" onClick={onClose} className="btn-soft px-5 py-3">
            {t("cancel")}
          </button>
        </div>
      </form>
    </Modal>
  );
}
