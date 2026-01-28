document.addEventListener('DOMContentLoaded', function() {
    // Modal Logic
    var modal = document.getElementById('imageModal');
    var img = document.getElementById('resultImage');
    var modalImg = document.getElementById("img01");
    var span = document.getElementsByClassName("close")[0];

    if (img) {
        img.onclick = function(){
            modal.style.display = "block";
            modalImg.src = this.src;
        }
    }

    if (span) {
        span.onclick = function() {
            modal.style.display = "none";
        }
    }

    // Close on click outside
    window.onclick = function(event) {
        if (event.target == modal) {
            modal.style.display = "none";
        }
    }
});
