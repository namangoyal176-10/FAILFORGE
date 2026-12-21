const scenarios = [
  ["What if a payment request arrives twice?", "2 charges", "1 charge", "The fixed checkout reuses the first result when the same request key returns."],
  ["What if the inventory service stalls?", "3,000 ms", "600 ms", "A deadline cancels the slow call so the checkout can return a controlled error."],
  ["What if the ledger write fails?", "1 partial order", "0 partial orders", "A transaction rolls back the incomplete order when the ledger cannot be updated."]
];
const buttons = document.querySelectorAll(".options button");
buttons.forEach((button, index) => {
  button.addEventListener("click", () => {
    buttons.forEach(item => item.setAttribute("aria-pressed", String(item === button)));
    ["question", "bad", "good", "reason"].forEach((id, column) => {
      document.getElementById(id).textContent = scenarios[index][column];
    });
    document.getElementById("demo").dataset.scenario = String(index);
  });
});
