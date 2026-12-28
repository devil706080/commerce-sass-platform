const assert = require("node:assert/strict");
const { test } = require("node:test");
const load = require("./load.cjs");

function setup() {
  const records = [0, 3].map((sort_order, i) => ({ id: String(i), url: "asset" + i, sort_order }));
  const calls = [];
  const catalogueApi = {
    productImages: async () => records,
    addProductImage: async (product, data) => calls.push(["add", product, data.sort_order]),
    updateProductImage: async (product, id, patch) => calls.push(["edit", product, id, patch.sort_order]),
    deleteProductImage: async (product, id) => calls.push(["remove", product, id]),
  };
  const api = load("src/lib/catalogue.ts", { "./keycloak": {} });
  const helpers = load("src/features/catalogue/productImages.ts", {
    "@/lib/catalogue": {
      ...api, catalogueApi,
      uploadProductImage: async file => ({ id: file.name, url: file.name }),
      mediaAssetId: url => url,
      deleteUploadedImage: async id => calls.push(["cleanup", id]),
    },
  });
  return { ...helpers, calls, catalogueApi, records };
}

const file = name => new File(["test"], name, { type: "image/jpeg" });

test("multiple selections respect the limit, reject duplicates and validate files", () => {
  const { addPhotos } = setup();
  const files = Array.from({ length: 6 }, (_, i) => file(String(i)));
  assert.equal(addPhotos([], files).length, 6);
  assert.throws(() => addPhotos(files, [file("extra")]), /up to 6/);
  assert.throws(() => addPhotos([files[0]], [files[0]]), /already/);
  assert.throws(() => addPhotos([], [new File(["data"], "x")]), /JPEG/);
  assert.throws(() => addPhotos([], [new File([], "x")]), /non-empty/);
});

test("primary selection reorders without mutating the original or uploading again", async () => {
  const { movePhoto, savePhotos, calls, records } = setup();
  await savePhotos("p", "Test", records, records);
  await savePhotos("p", "Test", records, movePhoto(records, 1, 0));
  assert.equal(records[0].id, "0");
  assert.deepEqual(calls, [["edit", "p", "1", 0], ["edit", "p", "0", 1]]);
});

test("replace adds new photos before removing existing links and cleaning up", async () => {
  const { savePhotos, calls, records } = setup();
  await savePhotos("p", "Test", records, [records[0], file("a"), file("b")]);
  assert.deepEqual(calls, [["add","p",1], ["add","p",2], ["remove","p","1"], ["cleanup","asset1"]]);
});

test("stale edits abort and failed links do not remove existing photos", async () => {
  const { savePhotos, calls, catalogueApi, records } = setup();
  await assert.rejects(savePhotos("p", "Test", [], [file("a")]), /changed elsewhere/);
  catalogueApi.addProductImage = async () => { throw new Error("failed"); };
  await assert.rejects(savePhotos("p", "Test", records, [file("a")]), /failed/);
  assert.deepEqual(calls, [["cleanup", "a"]]);
});
