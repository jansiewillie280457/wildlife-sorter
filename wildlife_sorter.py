#!/usr/bin/env python3
"""
Wildlife Sorter - sorts wildlife photos into species folders and adds species keywords.

It uses BioCLIP 2, a free AI model trained on hundreds of thousands of species,
and only lets it choose from the animals in species.csv (edit that file to add more).
Everything runs on this Mac; no photos are uploaded anywhere.

Your original photos are never moved or changed (unless you choose --tag-originals,
which only adds keywords to them). Sorted COPIES go into the output folder:

    Output/Mammals/Leopard/...
    Output/Birds/Lilac-breasted Roller/...
    Output/_Check me/<best guess>/...     (the AI was not sure)
    Output/_No animal/...                 (landscapes, cars, people, ...)

You can stop at any time (Ctrl+C or close the window) and run again: it carries on
where it stopped, using the log file _sorting_log.csv in the output folder.
"""
import argparse
import csv
import hashlib
import io
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


# ----------------------------------------------------------------------------- taxonomy
# BioCLIP was trained on full taxonomic names, so giving it the whole tree
# (class, order, family) keeps groups apart: owls vs eagles, mongooses vs genets.
def _m(names, phylum, cls, order, family):
    return {n: (phylum, cls, order, family) for n in names.split()}

TAXONOMY = {}
C = "Chordata"
for args in [
    # ---- mammals
    ("Panthera Acinonyx Caracal Leptailurus Felis", C, "Mammalia", "Carnivora", "Felidae"),
    ("Crocuta Parahyaena Proteles", C, "Mammalia", "Carnivora", "Hyaenidae"),
    ("Lycaon Canis Otocyon Vulpes", C, "Mammalia", "Carnivora", "Canidae"),
    ("Mellivora Ictonyx Aonyx Hydrictis", C, "Mammalia", "Carnivora", "Mustelidae"),
    ("Civettictis Genetta", C, "Mammalia", "Carnivora", "Viverridae"),
    ("Suricata Mungos Helogale Herpestes Cynictis Atilax Ichneumia", C, "Mammalia", "Carnivora", "Herpestidae"),
    ("Arctocephalus", C, "Mammalia", "Carnivora", "Otariidae"),
    ("Loxodonta", C, "Mammalia", "Proboscidea", "Elephantidae"),
    ("Ceratotherium Diceros", C, "Mammalia", "Perissodactyla", "Rhinocerotidae"),
    ("Equus", C, "Mammalia", "Perissodactyla", "Equidae"),
    ("Hippopotamus", C, "Mammalia", "Artiodactyla", "Hippopotamidae"),
    ("Giraffa", C, "Mammalia", "Artiodactyla", "Giraffidae"),
    ("Phacochoerus Potamochoerus", C, "Mammalia", "Artiodactyla", "Suidae"),
    ("Syncerus Aepyceros Tragelaphus Taurotragus Hippotragus Oryx Connochaetes Alcelaphus "
     "Damaliscus Antidorcas Kobus Redunca Pelea Oreotragus Raphicerus Sylvicapra Cephalophus "
     "Philantomba Neotragus Ourebia", C, "Mammalia", "Artiodactyla", "Bovidae"),
    ("Eubalaena", C, "Mammalia", "Artiodactyla", "Balaenidae"),
    ("Megaptera", C, "Mammalia", "Artiodactyla", "Balaenopteridae"),
    ("Tursiops", C, "Mammalia", "Artiodactyla", "Delphinidae"),
    ("Papio Chlorocebus Cercopithecus", C, "Mammalia", "Primates", "Cercopithecidae"),
    ("Otolemur Galago", C, "Mammalia", "Primates", "Galagidae"),
    ("Procavia", C, "Mammalia", "Hyracoidea", "Procaviidae"),
    ("Orycteropus", C, "Mammalia", "Tubulidentata", "Orycteropodidae"),
    ("Smutsia", C, "Mammalia", "Pholidota", "Manidae"),
    ("Hystrix", C, "Mammalia", "Rodentia", "Hystricidae"),
    ("Pedetes", C, "Mammalia", "Rodentia", "Pedetidae"),
    ("Paraxerus Xerus", C, "Mammalia", "Rodentia", "Sciuridae"),
    ("Rhabdomys", C, "Mammalia", "Rodentia", "Muridae"),
    ("Lepus", C, "Mammalia", "Lagomorpha", "Leporidae"),
    # ---- birds: non-passerines
    ("Struthio", C, "Aves", "Struthioniformes", "Struthionidae"),
    ("Ardeotis Neotis Afrotis Lophotis Lissotis", C, "Aves", "Otidiformes", "Otididae"),
    ("Sagittarius", C, "Aves", "Accipitriformes", "Sagittariidae"),
    ("Polemaetus Aquila Hieraaetus Stephanoaetus Terathopius Circaetus Haliaeetus Lophaetus "
     "Clanga Elanus Milvus Buteo Kaupifalco Polyboroides Micronisus Melierax Accipiter Circus "
     "Gyps Torgos Trigonoceps Necrosyrtes Gypaetus", C, "Aves", "Accipitriformes", "Accipitridae"),
    ("Pandion", C, "Aves", "Accipitriformes", "Pandionidae"),
    ("Falco Polihierax", C, "Aves", "Falconiformes", "Falconidae"),
    ("Bubo Scotopelia Ptilopsis Otus Glaucidium Asio Strix", C, "Aves", "Strigiformes", "Strigidae"),
    ("Tyto", C, "Aves", "Strigiformes", "Tytonidae"),
    ("Caprimulgus", C, "Aves", "Caprimulgiformes", "Caprimulgidae"),
    ("Apus Cypsiurus", C, "Aves", "Apodiformes", "Apodidae"),
    ("Bucorvus", C, "Aves", "Bucerotiformes", "Bucorvidae"),
    ("Tockus Lophoceros Bycanistes", C, "Aves", "Bucerotiformes", "Bucerotidae"),
    ("Upupa", C, "Aves", "Bucerotiformes", "Upupidae"),
    ("Phoeniculus Rhinopomastus", C, "Aves", "Bucerotiformes", "Phoeniculidae"),
    ("Coracias Eurystomus", C, "Aves", "Coraciiformes", "Coraciidae"),
    ("Halcyon Ispidina Corythornis Ceryle Megaceryle", C, "Aves", "Coraciiformes", "Alcedinidae"),
    ("Merops", C, "Aves", "Coraciiformes", "Meropidae"),
    ("Corythaixoides Gallirex Tauraco", C, "Aves", "Musophagiformes", "Musophagidae"),
    ("Centropus Chrysococcyx Clamator", C, "Aves", "Cuculiformes", "Cuculidae"),
    ("Colius Urocolius", C, "Aves", "Coliiformes", "Coliidae"),
    ("Lybius Tricholaema Trachyphonus", C, "Aves", "Piciformes", "Lybiidae"),
    ("Campethera Chloropicus Dendropicos", C, "Aves", "Piciformes", "Picidae"),
    ("Indicator", C, "Aves", "Piciformes", "Indicatoridae"),
    ("Columba Treron Streptopelia Spilopelia Oena Turtur", C, "Aves", "Columbiformes", "Columbidae"),
    ("Pterocles", C, "Aves", "Pterocliformes", "Pteroclidae"),
    ("Poicephalus", C, "Aves", "Psittaciformes", "Psittacidae"),
    ("Agapornis", C, "Aves", "Psittaciformes", "Psittaculidae"),
    ("Numida Guttera", C, "Aves", "Galliformes", "Numididae"),
    ("Pternistis Ortygornis Campocolinus", C, "Aves", "Galliformes", "Phasianidae"),
    ("Alopochen Plectropterus Sarkidiornis Dendrocygna Anas Tadorna Spatula", C, "Aves", "Anseriformes", "Anatidae"),
    ("Tachybaptus", C, "Aves", "Podicipediformes", "Podicipedidae"),
    ("Microcarbo Phalacrocorax", C, "Aves", "Suliformes", "Phalacrocoracidae"),
    ("Anhinga", C, "Aves", "Suliformes", "Anhingidae"),
    ("Morus", C, "Aves", "Suliformes", "Sulidae"),
    ("Pelecanus", C, "Aves", "Pelecaniformes", "Pelecanidae"),
    ("Ardea Egretta Bubulcus Ardeola Butorides Nycticorax", C, "Aves", "Pelecaniformes", "Ardeidae"),
    ("Scopus", C, "Aves", "Pelecaniformes", "Scopidae"),
    ("Threskiornis Bostrychia Plegadis Geronticus Platalea", C, "Aves", "Pelecaniformes", "Threskiornithidae"),
    ("Mycteria Ephippiorhynchus Leptoptilos Ciconia Anastomus", C, "Aves", "Ciconiiformes", "Ciconiidae"),
    ("Phoenicopterus Phoeniconaias", C, "Aves", "Phoenicopteriformes", "Phoenicopteridae"),
    ("Balearica Grus", C, "Aves", "Gruiformes", "Gruidae"),
    ("Fulica Gallinula Porphyrio Zapornia", C, "Aves", "Gruiformes", "Rallidae"),
    ("Actophilornis", C, "Aves", "Charadriiformes", "Jacanidae"),
    ("Vanellus Charadrius", C, "Aves", "Charadriiformes", "Charadriidae"),
    ("Burhinus", C, "Aves", "Charadriiformes", "Burhinidae"),
    ("Himantopus Recurvirostra", C, "Aves", "Charadriiformes", "Recurvirostridae"),
    ("Actitis Tringa Calidris", C, "Aves", "Charadriiformes", "Scolopacidae"),
    ("Rhinoptilus Cursorius", C, "Aves", "Charadriiformes", "Glareolidae"),
    ("Chroicocephalus Larus Hydroprogne Thalasseus Chlidonias", C, "Aves", "Charadriiformes", "Laridae"),
    ("Spheniscus", C, "Aves", "Sphenisciformes", "Spheniscidae"),
    # ---- birds: passerines
    ("Dicrurus", C, "Aves", "Passeriformes", "Dicruridae"),
    ("Urolestes Lanius Eurocephalus", C, "Aves", "Passeriformes", "Laniidae"),
    ("Prionops", C, "Aves", "Passeriformes", "Vangidae"),
    ("Nilaus Dryoscopus Laniarius Telophorus Chlorophoneus Malaconotus Tchagra", C, "Aves", "Passeriformes", "Malaconotidae"),
    ("Batis", C, "Aves", "Passeriformes", "Platysteiridae"),
    ("Terpsiphone", C, "Aves", "Passeriformes", "Monarchidae"),
    ("Melaenornis Muscicapa Cossypha Cercotrichas Oenanthe Myrmecocichla Saxicola Thamnolaea", C, "Aves", "Passeriformes", "Muscicapidae"),
    ("Oriolus", C, "Aves", "Passeriformes", "Oriolidae"),
    ("Corvus", C, "Aves", "Passeriformes", "Corvidae"),
    ("Lamprotornis Cinnyricinclus Creatophora Onychognathus Acridotheres", C, "Aves", "Passeriformes", "Sturnidae"),
    ("Buphagus", C, "Aves", "Passeriformes", "Buphagidae"),
    ("Turdoides", C, "Aves", "Passeriformes", "Leiothrichidae"),
    ("Pycnonotus Andropadus", C, "Aves", "Passeriformes", "Pycnonotidae"),
    ("Turdus", C, "Aves", "Passeriformes", "Turdidae"),
    ("Cisticola Prinia Apalis Camaroptera", C, "Aves", "Passeriformes", "Cisticolidae"),
    ("Sylvietta", C, "Aves", "Passeriformes", "Macrosphenidae"),
    ("Zosterops", C, "Aves", "Passeriformes", "Zosteropidae"),
    ("Melaniparus", C, "Aves", "Passeriformes", "Paridae"),
    ("Anthoscopus", C, "Aves", "Passeriformes", "Remizidae"),
    ("Hirundo Cecropis Ptyonoprogne", C, "Aves", "Passeriformes", "Hirundinidae"),
    ("Mirafra Calendulauda Chersomanes Eremopterix", C, "Aves", "Passeriformes", "Alaudidae"),
    ("Motacilla Macronyx Anthus", C, "Aves", "Passeriformes", "Motacillidae"),
    ("Cinnyris Chalcomitra Hedydipna Nectarinia Anthobaphes", C, "Aves", "Passeriformes", "Nectariniidae"),
    ("Promerops", C, "Aves", "Passeriformes", "Promeropidae"),
    ("Passer Gymnoris", C, "Aves", "Passeriformes", "Passeridae"),
    ("Plocepasser Philetairus Bubalornis Ploceus Amblyospiza Sporopipes Quelea Euplectes", C, "Aves", "Passeriformes", "Ploceidae"),
    ("Vidua", C, "Aves", "Passeriformes", "Viduidae"),
    ("Uraeginthus Granatina Estrilda Pytilia Lagonosticta Spermestes Amadina", C, "Aves", "Passeriformes", "Estrildidae"),
    ("Crithagra Serinus", C, "Aves", "Passeriformes", "Fringillidae"),
    ("Emberiza", C, "Aves", "Passeriformes", "Emberizidae"),
    # ---- reptiles & frogs
    ("Crocodylus", C, "Reptilia", "Crocodylia", "Crocodylidae"),
    ("Varanus", C, "Reptilia", "Squamata", "Varanidae"),
    ("Chamaeleo", C, "Reptilia", "Squamata", "Chamaeleonidae"),
    ("Acanthocercus Agama", C, "Reptilia", "Squamata", "Agamidae"),
    ("Trachylepis", C, "Reptilia", "Squamata", "Scincidae"),
    ("Python", C, "Reptilia", "Squamata", "Pythonidae"),
    ("Dendroaspis Naja", C, "Reptilia", "Squamata", "Elapidae"),
    ("Bitis", C, "Reptilia", "Squamata", "Viperidae"),
    ("Dispholidus", C, "Reptilia", "Squamata", "Colubridae"),
    ("Stigmochelys", C, "Reptilia", "Testudines", "Testudinidae"),
    ("Pelomedusa Pelusios", C, "Reptilia", "Testudines", "Pelomedusidae"),
    ("Chiromantis", C, "Amphibia", "Anura", "Rhacophoridae"),
    ("Sclerophrys", C, "Amphibia", "Anura", "Bufonidae"),
]:
    TAXONOMY.update(_m(*args))

# Names that are a whole group rather than a species: their full lineage.
GROUPS = {
    "Chiroptera": "Animalia Chordata Mammalia Chiroptera",
    "Lepidoptera": "Animalia Arthropoda Insecta Lepidoptera",
    "Scarabaeinae": "Animalia Arthropoda Insecta Coleoptera Scarabaeidae Scarabaeinae",
    "Odonata": "Animalia Arthropoda Insecta Odonata",
    "Araneae": "Animalia Arthropoda Arachnida Araneae",
}


def lineage(scientific):
    """'Circaetus cinereus' -> 'Animalia Chordata Aves Accipitriformes Accipitridae Circaetus cinereus'"""
    scientific = (scientific or "").strip()
    if not scientific:
        return ""
    if scientific in GROUPS:
        return GROUPS[scientific]
    genus = scientific.split()[0]
    t = TAXONOMY.get(genus)
    if not t:
        return ""
    return " ".join(("Animalia",) + t + (scientific,))


HERE = Path(__file__).resolve().parent
# Work offline when every AI model is already downloaded (fast start, no internet needed,
# nothing that can time out). Only go online to fetch a model that is still missing.
_HF_CACHE = Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface")) / "hub"
_NEEDED = ["models--imageomics--bioclip-2"]
if all((_HF_CACHE / m / "snapshots").is_dir() for m in _NEEDED):
    os.environ["HF_HUB_OFFLINE"] = "1"
else:
    os.environ.pop("HF_HUB_OFFLINE", None)
    os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", "120")   # slow connections: don't give up after 10 s
    os.environ.setdefault("HF_HUB_ETAG_TIMEOUT", "30")
os.environ.setdefault("HF_HUB_DISABLE_IMPLICIT_TOKEN", "1")
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")

PHOTO_EXTS = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".heic", ".heif"}
RAW_EXTS = {".cr2", ".cr3", ".nef", ".arw", ".orf", ".raf", ".rw2", ".dng", ".pef", ".srw"}
# Formats exiftool can write keywords into directly; RAW files get a .xmp sidecar instead
# (Lightroom and Bridge read .xmp sidecars).
EMBED_KEYWORD_EXTS = {".jpg", ".jpeg", ".tif", ".tiff", ".png", ".heic", ".heif", ".dng"}

NO_ANIMAL_PROMPTS = {
    "Landscape": "a photo of a landscape with no animals",
    "Sky or sunset": "a photo of the sky or a sunset",
    "Vehicle": "a photo of a car or safari vehicle",
    "People": "a photo of people",
    "Trees and plants": "a photo of trees and plants",
    "Flowers": "a photo of flowers",
    "Buildings or camp": "a photo of a building, tent or campsite",
    "Road": "a photo of a dirt road",
    "Water": "a photo of a river or waterhole with no animals",
}

MODELS = {
    "bioclip-2": "hf-hub:imageomics/bioclip-2",   # most accurate (ViT-L/14)
    "bioclip": "hf-hub:imageomics/bioclip",       # about 3x faster, a bit less accurate
}

LOG_NAME = "_sorting_log.csv"
LOG_FIELDS = ["source", "copy", "group", "species", "scientific_name", "confidence",
              "status", "second_guess", "second_confidence", "third_guess", "third_confidence"]


# ----------------------------------------------------------------------------- labels
class Label:
    def __init__(self, group, common, scientific, regions=""):
        self.group, self.common, self.scientific = group, common, scientific
        self.regions = regions.lower().split()

    @property
    def is_animal(self):
        return self.group != "_No animal"

    def keywords(self):
        if not self.is_animal:
            return []
        kws = [self.common.upper()]
        group_kw = {"Mammals": "MAMMAL", "Birds": "BIRD", "Reptiles": "REPTILE",
                    "Frogs": "FROG", "Insects and Spiders": "INSECT"}.get(self.group, self.group.upper())
        kws.append(group_kw)
        if " " in self.scientific:  # only real binomial names, not "Chiroptera"
            kws.append(self.scientific)
        return kws


REGIONS = {"kruger": "Kruger Park", "kgalagadi": "Kgalagadi", "all": "All of southern Africa"}


def load_labels(species_csv, region="all"):
    """Read species.csv. With a region, only animals found there are used
    (a species with an empty 'regions' column is always used)."""
    labels = []
    with open(species_csv, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            common = (row.get("common_name") or "").strip()
            if not common or common.startswith("#"):
                continue
            lab = Label((row.get("group") or "Other").strip(), common,
                        (row.get("scientific_name") or "").strip(), row.get("regions") or "")
            if region != "all" and lab.regions and region not in lab.regions:
                continue
            labels.append(lab)
    if not labels:
        sys.exit(f"No species found in {species_csv}")
    for name in NO_ANIMAL_PROMPTS:
        labels.append(Label("_No animal", name, ""))
    return labels


def prompts_for(label):
    if not label.is_animal:
        return [NO_ANIMAL_PROMPTS[label.common]]
    p = [f"a photo of {label.common}."]
    full = lineage(label.scientific)
    if full:
        # BioCLIP's own training formats: taxonomic, and taxonomic + common name
        p.append(f"a photo of {full}.")
        p.append(f"a photo of {full} with common name {label.common}.")
    elif label.scientific:
        p.append(f"a photo of {label.scientific}.")
        p.append(f"a photo of {label.scientific} with common name {label.common}.")
    return p


def safe_name(s):
    return "".join(c for c in s if c not in '/\\:*?"<>|').strip() or "Unknown"


# ----------------------------------------------------------------------------- model
class Classifier:
    def __init__(self, model_key, labels, cache_dir):
        import torch
        import open_clip
        self.torch = torch
        if torch.backends.mps.is_available():
            self.device = "mps"        # Apple Silicon graphics chip
        elif torch.cuda.is_available():
            self.device = "cuda"
        else:
            self.device = "cpu"
        name = MODELS[model_key]
        print(f"Loading AI model {model_key} on {self.device} (first time downloads ~1-2 GB)...")
        self.model, _, self.preprocess = open_clip.create_model_and_transforms(name)
        self.model = self.model.to(self.device).eval()
        self.labels = labels
        self.text_features = self._text_features(open_clip.get_tokenizer(name), model_key, cache_dir)

    def _text_features(self, tokenizer, model_key, cache_dir):
        torch = self.torch
        key = hashlib.sha1(("v3|" + model_key + "|" + "|".join(
            f"{l.group}/{l.common}/{l.scientific}" for l in self.labels)).encode()).hexdigest()[:16]
        cache = Path(cache_dir) / f"text_{key}.pt"
        if cache.exists():
            return torch.load(cache, map_location=self.device)
        print(f"Preparing {len(self.labels)} species names (only needed once)...")
        feats = []
        with torch.no_grad():
            for lab in self.labels:
                tokens = tokenizer(prompts_for(lab)).to(self.device)
                f = self.model.encode_text(tokens)
                f = f / f.norm(dim=-1, keepdim=True)
                f = f.mean(dim=0)
                feats.append(f / f.norm())
        feats = torch.stack(feats)
        cache.parent.mkdir(parents=True, exist_ok=True)
        torch.save(feats.cpu(), cache)
        return feats

    def classify(self, images):
        """images: list of PIL images -> list of [(label_index, probability), ...] top 3"""
        torch = self.torch
        # Look twice: the whole photo, and zoomed in on the middle (where the
        # photographer usually puts the animal). Small birds get far more detail.
        views = []
        for im in images:
            w, h = im.size
            cw, ch = int(w * 0.55), int(h * 0.55)
            left, top = (w - cw) // 2, (h - ch) // 2
            views.append(self.preprocess(im))
            views.append(self.preprocess(im.crop((left, top, left + cw, top + ch))))
        batch = torch.stack(views).to(self.device)
        with torch.no_grad():
            f = self.model.encode_image(batch)
            f = f / f.norm(dim=-1, keepdim=True)
            logits = 100.0 * f @ self.text_features.T
            p = logits.softmax(dim=-1).cpu().view(len(images), 2, -1)
            # use whichever view the AI is more certain about, blended with the other
            sure = p.max(dim=-1).values                      # [n, 2]
            wts = torch.softmax(sure * 4, dim=1).unsqueeze(-1)
            probs = (p * wts).sum(dim=1)
        out = []
        for p in probs:
            vals, idx = p.topk(3)
            out.append([(int(i), float(v)) for i, v in zip(idx, vals)])
        return out

    def classify_groups(self, groups):
        """groups: per photo a list of (close-up image, weight). Only animal species are
        considered (MegaDetector already decided there is an animal).
        -> per photo [(label_index, probability), ...] top 3"""
        torch = self.torch
        flat, owner, wts = [], [], []
        for gi, g in enumerate(groups):
            for im, w in g:
                flat.append(self.preprocess(im))
                owner.append(gi)
                wts.append(w)
        if not flat:
            return [[] for _ in groups]
        animal_mask = torch.tensor([l.is_animal for l in self.labels], device=self.device)
        with torch.no_grad():
            f = self.model.encode_image(torch.stack(flat).to(self.device))
            f = f / f.norm(dim=-1, keepdim=True)
            logits = 100.0 * f @ self.text_features.T
            logits = logits.masked_fill(~animal_mask, float("-inf"))
            p = logits.softmax(dim=-1).cpu()
        out = []
        for gi in range(len(groups)):
            idx = [k for k, o in enumerate(owner) if o == gi]
            if not idx:
                out.append([])
                continue
            w = torch.tensor([wts[k] for k in idx]).unsqueeze(-1)
            prob = (p[idx] * w).sum(0) / w.sum()
            vals, top = prob.topk(3)
            out.append([(int(i), float(v)) for i, v in zip(top, vals)])
        return out


# ----------------------------------------------------------------------------- detector
class AnimalDetector:
    """MegaDetector (made for wildlife photos): finds animals, people and vehicles and
    draws a box around each. The species AI then only looks at a close-up of the animal."""
    URL = "https://github.com/agentmorris/MegaDetector/releases/download/v5.0/md_v5a.0.0.pt"
    NAMES = {"1": "animal", "2": "person", "3": "vehicle"}

    def __init__(self, cache_dir, device):
        try:
            import megadetector  # noqa: F401
        except ImportError:
            print("Installing MegaDetector (one time, a few minutes)...")
            subprocess.run([sys.executable, "-m", "pip", "install", "-q", "megadetector"], check=True)
        weights = Path(cache_dir) / "md_v5a.0.0.pt"
        if not weights.exists() or weights.stat().st_size < 200_000_000:
            print("Downloading MegaDetector model (one time, 280 MB)...")
            import urllib.request
            weights.parent.mkdir(parents=True, exist_ok=True)
            part = weights.with_suffix(".part")
            urllib.request.urlretrieve(self.URL, part)
            os.replace(part, weights)
        from megadetector.detection.run_detector import load_detector
        try:
            self.det = load_detector(str(weights), detector_options={"device": device})
        except TypeError:
            self.det = load_detector(str(weights))

    def detect(self, image):
        """-> list of (kind, confidence, (x, y, w, h) as fractions of the photo)"""
        r = self.det.generate_detections_one_image(image, "photo", detection_threshold=0.1)
        return [(self.NAMES.get(str(d["category"]), "other"), float(d["conf"]), tuple(d["bbox"]))
                for d in (r.get("detections") or [])]


def decide(detections):
    """-> ('animal', boxes) / ('People', []) / ('Vehicles', []) / ('No animal found', [])"""
    animals = sorted([d for d in detections if d[0] == "animal" and d[1] >= 0.2], key=lambda d: -d[1])
    a = animals[0][1] if animals else 0.0
    p = max([d[1] for d in detections if d[0] == "person"] or [0.0])
    v = max([d[1] for d in detections if d[0] == "vehicle"] or [0.0])
    if p >= 0.3 and p >= a:
        return "People", []
    if animals:
        return "animal", animals[:3]
    if v >= 0.4:
        return "Vehicles", []
    return "No animal found", []


def close_up(image, box, pad=0.25):
    """Square close-up around a detection box, with some room around the animal."""
    W, H = image.size
    x, y, w, h = box
    cx, cy = (x + w / 2) * W, (y + h / 2) * H
    side = max(w * W, h * H) * (1 + 2 * pad)
    side = max(side, 64)
    l, t = max(0, cx - side / 2), max(0, cy - side / 2)
    r, b = min(W, cx + side / 2), min(H, cy + side / 2)
    return image.crop((int(l), int(t), int(r), int(b)))


# ----------------------------------------------------------------------------- images
def load_image(path):
    from PIL import Image, ImageOps
    ext = path.suffix.lower()
    if ext in RAW_EXTS:
        import rawpy
        with rawpy.imread(str(path)) as raw:
            thumb = raw.extract_thumb()
        if thumb.format == rawpy.ThumbFormat.JPEG:
            img = Image.open(io.BytesIO(thumb.data))
        else:
            img = Image.fromarray(thumb.data)
    else:
        img = Image.open(path)
    img.draft("RGB", (1280, 1280))  # decode big JPEGs at reduced size: much faster
    img = ImageOps.exif_transpose(img)
    img = img.convert("RGB")
    img.thumbnail((1280, 1280))
    return img


def find_photos(sources, exclude):
    exclude = exclude.resolve()
    for src in sources:
        for root, dirs, files in os.walk(src):
            rootp = Path(root).resolve()
            if rootp == exclude or exclude in rootp.parents:
                dirs[:] = []
                continue
            dirs[:] = sorted(d for d in dirs if not d.startswith(".")
                             and " - Sorted" not in d          # our own output folders
                             and not d.endswith((".photoslibrary", ".lrlibrary", ".lrdata")))
            for fn in sorted(files):
                if fn.startswith("."):
                    continue
                p = Path(root) / fn
                if p.suffix.lower() in PHOTO_EXTS | RAW_EXTS:
                    yield p


# ----------------------------------------------------------------------------- keywords
def find_exiftool():
    local = HERE / "exiftool" / "exiftool"
    if local.exists():
        return ["perl", str(local)]
    found = shutil.which("exiftool")
    return [found] if found else None


class ExifTool:
    """Keeps one exiftool running and feeds it files (fast for tens of thousands of files)."""

    def __init__(self, cmd):
        self.p = subprocess.Popen(cmd + ["-stay_open", "True", "-@", "-"],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, text=True, encoding="utf-8")

    def run(self, args):
        self.p.stdin.write("\n".join(args) + "\n-execute\n")
        self.p.stdin.flush()
        out = []
        while True:
            line = self.p.stdout.readline()
            if not line or line.strip() == "{ready}":
                break
            out.append(line)
        return "".join(out)

    def add_keywords(self, path, keywords):
        if not keywords:
            return
        kw_args = []
        for k in keywords:
            # "-=" then "+=" adds the keyword without making duplicates
            kw_args += [f"-XMP-dc:Subject-={k}", f"-XMP-dc:Subject+={k}"]
        ext = path.suffix.lower()
        if ext in EMBED_KEYWORD_EXTS:
            if ext in {".jpg", ".jpeg", ".tif", ".tiff"}:
                for k in keywords:
                    kw_args += [f"-IPTC:Keywords-={k}", f"-IPTC:Keywords+={k}"]
                kw_args += ["-IPTC:CodedCharacterSet=UTF8"]
            self.run(["-overwrite_original", "-P"] + kw_args + [str(path)])
        else:  # RAW: write a Lightroom-style sidecar  IMG_1234.xmp
            sidecar = path.with_suffix(".xmp")
            if sidecar.exists():
                self.run(["-overwrite_original"] + kw_args + [str(sidecar)])
            else:
                self.run(["-o", str(sidecar)] + kw_args + [str(path)])

    def close(self):
        try:
            self.p.stdin.write("-stay_open\nFalse\n")
            self.p.stdin.flush()
            self.p.wait(timeout=10)
        except Exception:
            self.p.kill()


# ----------------------------------------------------------------------------- region
def ask_region(folder_names):
    """Ask on the Mac which area the photos are from. Returns a key of REGIONS, or None if cancelled."""
    where = ", ".join(folder_names)[:120]
    # "with timeout": otherwise macOS gives up on an unanswered window after 2 minutes
    script = ('with timeout of 86400 seconds\n'
              'activate\n'
              'return button returned of (display dialog "Where were the photos in  \\"' + where.replace('"', "'") +
              '\\"  taken?\\n\\nThe AI then only considers animals and birds that occur there."'
              ' buttons {"All of southern Africa", "Kgalagadi", "Kruger Park"} default button "Kruger Park"'
              ' with title "Wildlife Sorter - Region")\n'
              'end timeout')
    try:
        r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=86400)
    except Exception:
        return "all"            # not on a Mac: use everything
    if r.returncode != 0:
        if "-128" in r.stderr:      # cancelled
            return None
        print(f"Region window failed ({r.stderr.strip()}) - using all of southern Africa.")
        return "all"
    ans = r.stdout.strip()
    return {"Kruger Park": "kruger", "Kgalagadi": "kgalagadi"}.get(ans, "all")


# ----------------------------------------------------------------------------- sorting
def unique_destination(folder, src, tag=None):
    """Never overwrite: cameras reuse file names (IMG_0001 comes round again)."""
    dest = folder / src.name
    if not dest.exists():
        return dest
    parent_tag = safe_name(tag or src.parent.name)
    dest = folder / f"{src.stem} ({parent_tag}){src.suffix}"
    n = 2
    while dest.exists():
        dest = folder / f"{src.stem} ({parent_tag} {n}){src.suffix}"
        n += 1
    return dest


def read_log(log_path):
    done = set()
    if log_path.exists():
        with open(log_path, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                done.add(row["source"])
    return done


def main(argv=None):
    ap = argparse.ArgumentParser(description="Sort wildlife photos into species folders.")
    ap.add_argument("sources", nargs="*", help="Folder(s) with photos")
    ap.add_argument("output", nargs="?", help="Folder for the sorted copies")
    ap.add_argument("--threshold", type=float, default=0.50,
                    help="How sure the AI must be (0-1) before a photo goes straight into a "
                         "species folder. Lower = fewer 'Check me' photos but more mistakes.")
    ap.add_argument("--model", choices=MODELS, default="bioclip-2")
    ap.add_argument("--move", action="store_true",
                    help="MOVE photos instead of copying (saves disk space).")
    ap.add_argument("--no-copy", action="store_true",
                    help="Do not copy at all: only write keywords and the log.")
    ap.add_argument("--tag-originals", action="store_true",
                    help="Also add species keywords to your original files.")
    ap.add_argument("--species", default=str(HERE / "species.csv"))
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--limit", type=int, default=0, help="Only do this many photos (for a test).")
    ap.add_argument("--download-only", action="store_true", help="Just download the AI model.")
    ap.add_argument("--status-file", help="Write progress here (used by the Wildlife Sorter app).")
    ap.add_argument("--name-tag", help="Added to a file name that already exists (e.g. the year).")
    ap.add_argument("--region", choices=list(REGIONS),
                    help="Only consider animals of this area. If left out you are asked (on a Mac).")
    args = ap.parse_args(argv)

    def report(text):
        if not args.status_file:
            return
        try:
            tmp = args.status_file + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(text + "\n")
            os.replace(tmp, args.status_file)
        except Exception:
            pass

    if args.download_only:
        labels = load_labels(args.species)
        Classifier(args.model, labels, HERE / "cache")
        print("Model ready.")
        return

    if len(args.sources) < 2 and not args.output:
        ap.error("give at least one source folder and an output folder")
    if args.output is None:
        args.output = args.sources.pop()
    sources = [Path(s).expanduser() for s in args.sources]
    out = Path(args.output).expanduser()
    for s in sources:
        if not s.is_dir():
            sys.exit(f"Folder not found: {s}")
    out.mkdir(parents=True, exist_ok=True)

    region = args.region
    if region is None:
        region = ask_region([s.name for s in sources])
        if region is None:
            print("Cancelled.")
            report("DONE\nCancelled - nothing was sorted.")
            return
    labels = load_labels(args.species, region)
    n_animals = sum(1 for l in labels if l.is_animal)
    print(f"Region: {REGIONS[region]} ({n_animals} species)")

    log_path = out / LOG_NAME
    done = read_log(log_path)
    print("Looking for photos...")
    report("FINDING")
    todo = [p for p in find_photos(sources, out) if str(p) not in done]
    # RAW + JPG pairs (same name): look at the JPG only and keep the RAW with it
    companions = {}
    jpg_of = {(p.parent, p.stem.lower()): p for p in todo if p.suffix.lower() in (".jpg", ".jpeg")}
    keep = []
    for p in todo:
        j = jpg_of.get((p.parent, p.stem.lower())) if p.suffix.lower() in RAW_EXTS else None
        if j is not None:
            companions.setdefault(j, []).append(p)
        else:
            keep.append(p)
    todo = keep
    if args.limit:
        todo = todo[:args.limit]
    print(f"{len(done)} photos already done earlier, {len(todo)} to do now.")
    if not todo:
        print("Nothing to do.")
        report("DONE\nNo new photos to sort - this folder was already done." if done
               else "DONE\nNo photos (JPG, HEIC, TIFF or RAW) were found in this folder.")
        return
    report(f"LOADING 0 {len(todo)}")

    exif_cmd = find_exiftool()
    exif = ExifTool(exif_cmd) if exif_cmd else None
    if not exif:
        print("WARNING: exiftool not found - photos will be sorted but keywords not added.")

    clf = Classifier(args.model, labels, HERE / "cache")
    report(f"LOADING 0 {len(todo)}")
    try:
        detector = AnimalDetector(HERE / "cache", clf.device)
        detector_problem = ""
    except Exception as e:
        print(f"WARNING: MegaDetector not available ({e}) - using the old method.")
        detector = None
        detector_problem = f"{type(e).__name__}: {e}"[:200]

    new_log = not log_path.exists()
    log_f = open(log_path, "a", newline="", encoding="utf-8")
    log = csv.DictWriter(log_f, fieldnames=LOG_FIELDS)
    if new_log:
        log.writeheader()

    # Load images in background threads while the AI works on the previous batch.
    def safe_load(p):
        try:
            return p, load_image(p), None
        except Exception as e:
            return p, None, e

    pool = ThreadPoolExecutor(max_workers=max(2, (os.cpu_count() or 4) - 2))
    q = queue.Queue(maxsize=4)

    def producer():
        for i in range(0, len(todo), args.batch):
            q.put(list(pool.map(safe_load, todo[i:i + args.batch])))
        q.put(None)

    threading.Thread(target=producer, daemon=True).start()

    counts, n, start = {}, 0, time.time()
    try:
        while True:
            items = q.get()
            if items is None:
                break
            good = [(p, im) for p, im, err in items if im is not None]
            for p, im, err in items:
                if err is not None:
                    print(f"  could not read {p.name}: {err}")
                    log.writerow({"source": str(p), "status": "unreadable"})
            if detector:
                kinds, groups = [], []
                for _, im in good:
                    try:
                        kind, boxes = decide(detector.detect(im))
                    except Exception as e:
                        print(f"  detector failed on a photo: {e}")
                        kind, boxes = "animal", [("animal", 1.0, (0.0, 0.0, 1.0, 1.0))]
                    kinds.append(kind)
                    groups.append([(close_up(im, bx), conf) for _, conf, bx in boxes])
                results = clf.classify_groups(groups)
            else:
                results = clf.classify([im for _, im in good]) if good else []
                kinds = ["animal"] * len(good)
            for (src, _), top, kind in zip(good, results, kinds):
                if kind != "animal" or not top:
                    lab = Label("_No animal", kind if kind != "animal" else "No animal found", "")
                    status, folder = "no animal", out / "_No animal" / safe_name(lab.common)
                    top = [(-1, 1.0)]
                else:
                    best_i, best_p = top[0]
                    lab = labels[best_i]
                    if not lab.is_animal:
                        status, folder = "no animal", out / "_No animal"
                    elif best_p >= args.threshold:
                        status, folder = "sorted", out / safe_name(lab.group) / safe_name(lab.common)
                    else:
                        status, folder = "check", out / "_Check me" / safe_name(lab.common)
                best_p = top[0][1]

                first_dest = None
                for f in [src] + companions.get(src, []):
                    dest = ""
                    if not args.no_copy:
                        folder.mkdir(parents=True, exist_ok=True)
                        if first_dest is not None and not first_dest.with_suffix(f.suffix).exists():
                            d = first_dest.with_suffix(f.suffix)     # RAW keeps the same name as its JPG
                        else:
                            d = unique_destination(folder, f, args.name_tag)
                        if args.move:
                            shutil.move(str(f), d)
                        else:
                            shutil.copy2(f, d)
                        sidecar = f.with_suffix(".xmp")       # bring Lightroom edits along
                        if sidecar.exists() and f.suffix.lower() in RAW_EXTS:
                            (shutil.move if args.move else shutil.copy2)(str(sidecar), d.with_suffix(".xmp"))
                        dest = str(d)
                        if first_dest is None:
                            first_dest = d

                    if exif:
                        kws = lab.keywords()
                        if status == "check":
                            kws = kws + ["CHECK ID"]
                        try:
                            if dest:
                                exif.add_keywords(Path(dest), kws)
                            if args.tag_originals and not args.move:
                                exif.add_keywords(f, kws)
                        except Exception as e:
                            print(f"  keywords failed for {f.name}: {e}")

                    row = {"source": str(f), "copy": dest, "group": lab.group,
                           "species": lab.common, "scientific_name": lab.scientific,
                           "confidence": f"{best_p:.2f}", "status": status}
                    for k, (i, pr) in zip(["second", "third"], top[1:]):
                        row[f"{k}_guess"], row[f"{k}_confidence"] = labels[i].common, f"{pr:.2f}"
                    log.writerow(row)
                if status == "sorted":
                    key = lab.common
                elif status == "no animal":
                    key = f"[no animal: {lab.common}]"
                else:
                    key = f"[{status}]"
                counts[key] = counts.get(key, 0) + 1

            n += len(items)
            log_f.flush()
            rate = n / max(time.time() - start, 1e-6)
            left = (len(todo) - n) / rate if rate else 0
            eta = f"{int(left // 3600)}h {int(left % 3600 // 60)}m"
            print(f"\r{n}/{len(todo)} photos  |  {rate:.1f} per second  |  "
                  f"about {eta} left   ", end="", flush=True)
            report(f"RUN {n} {len(todo)} {eta}")
    except KeyboardInterrupt:
        print("\nStopped. Run again to carry on where you left off.")
    finally:
        log_f.close()
        if exif:
            exif.close()
        pool.shutdown(wait=False, cancel_futures=True)

    print("\n\nDone. Summary:")
    summary = sorted(counts.items(), key=lambda kv: -kv[1])
    for k, v in summary:
        print(f"  {v:6d}  {k}")
    lines = [f"{v}  {k.replace('[check]', 'Check me (not sure)').replace('[no animal: ', 'No animal: ').replace(']', '')}"
             for k, v in summary]
    extra = f"\n... and {len(lines) - 12} more species" if len(lines) > 12 else ""
    warn = (f"\n\nNOTE for Claude: MegaDetector did not work: {detector_problem}"
            if detector_problem else "")
    report(f"DONE\nSorted {n} photos  (region: {REGIONS[region]}).\n\n" + "\n".join(lines[:12]) + extra + warn)
    print(f"\nSorted photos are in: {out}")
    print(f"Full list (with second and third guesses): {log_path}")



# ============================================================================= app mode
# The Desktop app only hands over the dropped folders; every question is asked from here,
# so improvements arrive with the automatic update (no rebuilding of the app needed).
SKIP_FILES = {"_progress.txt", "_progress.txt.tmp", "_program_output.txt", LOG_NAME, ".DS_Store"}


def _osa(script):
    """Run AppleScript; return (ok, output)."""
    full = "with timeout of 86400 seconds\nactivate\n" + script + "\nend timeout"
    try:
        r = subprocess.run(["osascript", "-e", full], capture_output=True, text=True, timeout=86400)
    except Exception as e:
        return False, str(e)
    return r.returncode == 0, (r.stdout if r.returncode == 0 else r.stderr).strip()


def _q(text):
    return '"' + text.replace("\\", "\\\\").replace('"', "'") + '"'


def ask(text, buttons, default, cancel=None):
    """Show a window with buttons; return the button pressed, or None for Cancel."""
    script = ("return button returned of (display dialog " + _q(text).replace("\n", '" & return & "') +
              " buttons {" + ", ".join(_q(b) for b in buttons) + "} default button " + _q(default) +
              ((" cancel button " + _q(cancel)) if cancel else "") + ' with title "Wildlife Sorter")')
    ok, out = _osa(script)
    return out if ok else None


def tell(text):
    ask(text, ["OK"], "OK")


def is_sorted_folder(p):
    return " - Sorted" in Path(p).name


def _set_status(status_file, text):
    if status_file:
        tmp = status_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text + "\n")
        os.replace(tmp, status_file)


def _read_status(status_file):
    try:
        return Path(status_file).read_text(encoding="utf-8")
    except Exception:
        return ""


def _load_settings():
    try:
        return json.loads((HERE / "settings.json").read_text())
    except Exception:
        return {}


def _save_settings(settings):
    try:
        (HERE / "settings.json").write_text(json.dumps(settings, indent=2))
    except Exception:
        pass


def get_library(near_folder):
    """The one Wildlife Library. First time: created next to the dropped folder."""
    settings = _load_settings()
    here_lib = Path(near_folder).parent / "Wildlife Library"
    lib = Path(settings["library"]) if settings.get("library") else None
    if lib is not None and lib.exists():
        return lib
    if lib is not None and not lib.exists():
        ans = ask(f"Your Wildlife Library was here:\n{lib}\n\nbut it cannot be found (is the drive "
                  f"connected?).\n\nStart a new library here instead?\n{here_lib}",
                  ["Cancel", "New library here"], "New library here", "Cancel")
    else:
        ans = ask("All sorted photos go into one Wildlife Library - every animal in one folder, "
                  f"from all years together.\n\nThe library will be made here:\n{here_lib}",
                  ["Cancel", "OK"], "OK", "Cancel")
    if not ans:
        return None
    here_lib.mkdir(parents=True, exist_ok=True)
    settings["library"] = str(here_lib.resolve())
    _save_settings(settings)
    return here_lib


def _forget_folder(lib, folder):
    """'Sort again': remove the earlier copies of this folder's photos from the library
    (only the copies - the original photos are never touched)."""
    log = lib / LOG_NAME
    if not log.exists():
        return 0
    prefix = str(folder) + os.sep
    with open(log, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    keep, removed = [], 0
    for r in rows:
        if (r.get("source") or "").startswith(prefix):
            c = r.get("copy") or ""
            for x in (c, str(Path(c).with_suffix(".xmp")) if c else ""):
                if x and Path(x).is_file() and Path(x).resolve().is_relative_to(lib.resolve()):
                    try:
                        os.remove(x)
                    except OSError:
                        pass
            removed += 1
        else:
            keep.append(r)
    with open(log, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=LOG_FIELDS)
        w.writeheader()
        for r in keep:
            w.writerow({k: r.get(k, "") for k in LOG_FIELDS})
    for root, dirs, files in os.walk(lib, topdown=False):      # drop folders that became empty
        if root != str(lib) and not [x for x in os.listdir(root) if x != ".DS_Store"]:
            try:
                for x in os.listdir(root):
                    os.remove(os.path.join(root, x))
                os.rmdir(root)
            except OSError:
                pass
    return removed


def app_sort(folder, status_file):
    folder = Path(folder)
    name = folder.name
    lib = get_library(folder)
    if lib is None:
        return f"{name}: skipped.", None
    choice = ask(f'Sort the photos in  "{name}"  into your Wildlife Library?\n\nLibrary: {lib}\n\n'
                 "Copies go straight into the right animal folders. Your original photos are not "
                 "changed. You can press Stop at any time and drop the folder again later to carry on.",
                 ["Cancel", "Test 200 photos", "Sort"], "Sort", "Cancel")
    if not choice:
        return f"{name}: skipped.", None
    # sorted before?
    prefix = str(folder) + os.sep
    done_before = 0
    if (lib / LOG_NAME).exists():
        with open(lib / LOG_NAME, newline="", encoding="utf-8") as f:
            done_before = sum(1 for r in csv.DictReader(f) if (r.get("source") or "").startswith(prefix))
    if done_before:
        again = ask(f'{done_before} photos from "{name}" are already in the library.\n\n'
                    "Carry on: only sort the photos that are not in the library yet.\n"
                    "Sort again: take this folder's photos out of the library and sort them again "
                    "with the newest version.", ["Cancel", "Sort again", "Carry on"], "Carry on", "Cancel")
        if not again:
            return f"{name}: skipped.", None
        if again == "Sort again":
            _forget_folder(lib, folder)
    argv = [str(folder), str(lib), "--status-file", status_file, "--name-tag", name]
    if choice == "Test 200 photos":
        argv += ["--limit", "200"]
    try:
        main(argv)
    except SystemExit as e:
        return f"{name}: {e}", None
    text = _read_status(status_file)
    text = text.split("\n", 1)[1].strip() if text.startswith("DONE") else "finished."
    return f"{name}  ->  Wildlife Library:\n{text}", lib


def _merge_target(dest_dir, src_file, tag):
    """Never overwrite: same file name from another year gets the year added."""
    d = dest_dir / src_file.name
    if not d.exists():
        return d
    d = dest_dir / f"{src_file.stem} ({tag}){src_file.suffix}"
    n = 2
    while d.exists():
        d = dest_dir / f"{src_file.stem} ({tag} {n}){src_file.suffix}"
        n += 1
    return d


def app_merge(folders, status_file):
    """Older '<year> - Sorted' folders: move their photos into the Wildlife Library."""
    lib = get_library(folders[0])
    if lib is None:
        return "Merge cancelled.", None
    names = ", ".join(Path(f).name for f in folders)
    ans = ask(f"Merge  {names}  into your Wildlife Library?\n\nLibrary: {lib}\n\n"
              "The photos are MOVED out of the sorted folder(s) into the right animal folders, so they "
              "are not stored twice. Your original photos are not touched.",
              ["Cancel", "Merge"], "Merge", "Cancel")
    if not ans:
        return "Merge cancelled.", None

    # what to move
    jobs = []
    for f in folders:
        f = Path(f)
        tag = f.name.split(" - Sorted")[0]
        for root, dirs, files in os.walk(f):
            for fn in files:
                p = Path(root) / fn
                if fn in SKIP_FILES or fn.startswith(".") or p.suffix.lower() == ".xmp":
                    continue
                jobs.append((f, tag, p))
    total, moved = len(jobs), 0
    log_rows, start = [], time.time()
    for k, (f, tag, p) in enumerate(jobs, 1):
        rel_dir = p.parent.relative_to(f)
        dest_dir = lib / rel_dir
        dest_dir.mkdir(parents=True, exist_ok=True)
        d = _merge_target(dest_dir, p, tag)
        shutil.move(str(p), str(d))
        side = p.with_suffix(".xmp")
        if side.exists():
            shutil.move(str(side), str(d.with_suffix(".xmp")))
        moved += 1
        log_rows.append((str(p), str(d)))
        if k % 25 == 0 or k == total:
            _set_status(status_file, f"RUN {k} {total} merging")
    # keep the logs, with the new places of the photos
    new_place = dict(log_rows)
    lib_log = lib / LOG_NAME          # the same list the sorter uses, so "Carry on" knows them
    new_file = not lib_log.exists()
    with open(lib_log, "a", newline="", encoding="utf-8") as out_f:
        w = csv.DictWriter(out_f, fieldnames=LOG_FIELDS)
        if new_file:
            w.writeheader()
        for f in folders:
            f = Path(f)
            log = f / LOG_NAME
            if log.exists():
                with open(log, newline="", encoding="utf-8") as in_f:
                    for row in csv.DictReader(in_f):
                        row["copy"] = new_place.get(row.get("copy") or "", row.get("copy") or "")
                        w.writerow({k: row.get(k, "") for k in LOG_FIELDS})
    # tidy up: move leftover log files to the library and remove the now-empty sorted folders
    for f in folders:
        f = Path(f)
        keep = lib / "_logs" / f.name
        for fn in SKIP_FILES:
            if (f / fn).exists() and fn != ".DS_Store":
                keep.mkdir(parents=True, exist_ok=True)
                shutil.move(str(f / fn), str(keep / fn))
        for root, dirs, files in os.walk(f, topdown=False):
            for fn in files:
                if fn == ".DS_Store":
                    try:
                        os.remove(os.path.join(root, fn))
                    except OSError:
                        pass
            try:
                os.rmdir(root)
            except OSError:
                pass
    species = sum(1 for g in lib.iterdir() if g.is_dir() and not g.name.startswith("_")
                  for s_ in g.iterdir() if s_.is_dir())
    return (f"Merged {moved} photos from {names} into the Wildlife Library.\n"
            f"The library now has {species} species folders.\n\n{lib}"), lib


def app_main(paths, status_file):
    paths = [Path(p) for p in paths if Path(p).is_dir()]
    if not paths:
        _set_status(status_file, "FINISHED\nPlease drop a FOLDER onto Wildlife Sorter (not single photos).")
        return
    results, open_path = [], None
    for p in [p for p in paths if not is_sorted_folder(p)]:
        text, out = app_sort(p, status_file)
        results.append(text)
        open_path = out or open_path
    merge = [p for p in paths if is_sorted_folder(p)]
    if merge:
        if any("(old" in p.name for p in merge):
            tell('Folders with "(old)" in the name are earlier results that were replaced. '
                 "They are left out of the merge - you can delete them.")
            merge = [p for p in merge if "(old" not in p.name]
        if merge:
            text, lib = app_merge(merge, status_file)
            results.append(text)
            open_path = lib or open_path
    final = "FINISHED\n" + "\n\n".join(results)
    if open_path:
        final += f"\nOPEN {open_path}"
    _set_status(status_file, final)

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--app":
        # Wildlife Sorter app: --app STATUS_FILE folder [folder ...]
        try:
            app_main(sys.argv[3:], sys.argv[2])
        except Exception as e:
            _set_status(sys.argv[2], f"FINISHED\nSomething went wrong: {type(e).__name__}: {e}")
            raise
    else:
        main()
