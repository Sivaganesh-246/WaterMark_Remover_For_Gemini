const $ = (id) => document.getElementById(id);
let selectedFile = null;
const drop = $("drop");
const input = $("file");

function choose(file) {
  if (!file || !file.name.toLowerCase().endsWith(".zip")) {
    $("st").textContent = "Please choose a .zip file.";
    $("st").className = "er";
    return;
  }
  if (file.size > 5 * 1024 * 1024) {
    $("st").textContent = "The ZIP is larger than the 5 MB Netlify upload limit.";
    $("st").className = "er";
    return;
  }
  selectedFile = file;
  $("fn").textContent = file.name;
  $("go").disabled = false;
  $("st").textContent = "";
  $("st").className = "";
}

drop.onclick = () => input.click();
input.onchange = () => choose(input.files[0]);
drop.ondragover = (event) => {
  event.preventDefault();
  drop.classList.add("over");
};
drop.ondragleave = () => drop.classList.remove("over");
drop.ondrop = (event) => {
  event.preventDefault();
  drop.classList.remove("over");
  choose(event.dataTransfer.files[0]);
};

$("go").onclick = async () => {
  const form = new FormData();
  form.append("zip", selectedFile);
  form.append("width", "25");
  form.append("height", "12");
  form.append("mode", $("mode").value);
  $("go").disabled = true;
  $("st").className = "";
  $("st").textContent = "Processing... this may take a while.";

  try {
    const response = await fetch("/process", { method: "POST", body: form });
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new Error(error.error || "Server error");
    }
    const summary = response.headers.get("X-Summary") || "";
    const blob = await response.blob();
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = selectedFile.name.replace(/\.zip$/i, "") + "_clean.zip";
    link.click();
    URL.revokeObjectURL(link.href);
    $("st").textContent = "Done. " + summary;
    $("st").className = "ok";
  } catch (error) {
    $("st").textContent = error.message;
    $("st").className = "er";
  }
  $("go").disabled = false;
};
