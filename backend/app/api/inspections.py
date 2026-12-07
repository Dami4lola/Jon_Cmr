"""
Job Inspection API endpoints
"""
import logging
import os

from fastapi import APIRouter, HTTPException, status, UploadFile, File, Body
from sqlmodel import select
from sqlalchemy.orm import selectinload

from ..models import JobInspection, InspectionPhoto, Job, User, Worker
from ..services.s3 import upload_file_to_s3, delete_file_from_s3, generate_presigned_url
from ..utils.files import validate_image_file, validate_file_size
from ..schemas.inspection import (
    InspectionCreate,
    InspectionUpdate,
    InspectionResponse,
    InspectionPhotoResponse,
)
from ..schemas.job import JobBrief
from .deps import DBSession, CurrentUser, CurrentWorker

logger = logging.getLogger(__name__)

router = APIRouter()


def _require_job_access(session, job: Job, current_user: User) -> None:
    """Managers see every inspection; anyone else must be a worker assigned to the job."""
    if current_user.is_manager:
        return
    worker = session.exec(select(Worker).where(Worker.user_id == current_user.id)).first()
    if not worker or not any(assigned.id == worker.id for assigned in job.assigned_workers):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not assigned to this job",
        )


def photo_to_response(photo: InspectionPhoto) -> InspectionPhotoResponse:
    return InspectionPhotoResponse(
        id=photo.id,
        inspection_id=photo.inspection_id,
        public_url=photo.public_url,
        image_url=generate_presigned_url(photo.public_url),
        caption=photo.caption,
        uploaded_at=photo.uploaded_at,
    )


def inspection_to_response(inspection: JobInspection) -> InspectionResponse:
    """Convert JobInspection model to response schema"""
    return InspectionResponse(
        id=inspection.id,
        type=inspection.type,
        date=inspection.date,
        customer_name=inspection.customer_name,
        is_company_truck_required=inspection.is_company_truck_required,
        materials_needed=inspection.materials_needed,
        special_tools_needed=inspection.special_tools_needed,
        existing_damage_notes=inspection.existing_damage_notes,
        flooring_protection_needed=inspection.flooring_protection_needed,
        dump_run_required=inspection.dump_run_required,
        customer_keeping_materials=inspection.customer_keeping_materials,
        materials_to_return=inspection.materials_to_return,
        inventory_used=inspection.inventory_used,
        pickup_required=inspection.pickup_required,
        damages_or_quality_concerns=inspection.damages_or_quality_concerns,
        scope_change_notes=inspection.scope_change_notes,
        job=JobBrief(
            id=inspection.job.id,
            title=inspection.job.title,
            client_name=inspection.job.client.name if inspection.job.client else "",
            start_date=inspection.job.start_date,
            end_date=inspection.job.end_date,
        ),
        photos=[photo_to_response(photo) for photo in inspection.photos],
    )


@router.get("/job/{job_id}", response_model=list[InspectionResponse])
def list_job_inspections(
    job_id: int,
    session: DBSession,
    current_user: CurrentUser,
):
    """List inspections for a specific job"""
    job = session.exec(
        select(Job).where(Job.id == job_id).options(selectinload(Job.assigned_workers))
    ).first()
    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Job not found",
        )
    _require_job_access(session, job, current_user)

    statement = (
        select(JobInspection)
        .where(JobInspection.job_id == job_id)
        .options(
            selectinload(JobInspection.job).selectinload(Job.client),
            selectinload(JobInspection.photos),
        )
        .order_by(JobInspection.date.desc())
    )
    inspections = session.exec(statement).all()

    return [inspection_to_response(insp) for insp in inspections]


@router.post("/job/{job_id}/{inspection_type}", response_model=InspectionResponse, status_code=status.HTTP_201_CREATED)
def create_inspection(
    job_id: int,
    inspection_type: str,
    data: InspectionCreate,
    session: DBSession,
    current_user: CurrentUser,
):
    """Create a new inspection for a job"""
    # Validate inspection type
    if inspection_type not in ["pre", "post"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Inspection type must be 'pre' or 'post'",
        )

    # Get worker profile
    worker = session.exec(
        select(Worker).where(Worker.user_id == current_user.id)
    ).first()

    if not worker and not current_user.is_manager:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Worker profile not found",
        )

    # Verify job exists and worker is assigned
    statement = (
        select(Job)
        .where(Job.id == job_id)
        .options(selectinload(Job.assigned_workers), selectinload(Job.client))
    )
    job = session.exec(statement).first()

    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Job not found",
        )

    _require_job_access(session, job, current_user)

    # Check if inspection of this type already exists
    existing = session.exec(
        select(JobInspection)
        .where(JobInspection.job_id == job_id)
        .where(JobInspection.type == inspection_type)
    ).first()

    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{inspection_type.title()}-inspection already exists for this job",
        )

    # Create inspection
    inspection = JobInspection(
        job_id=job_id,
        type=inspection_type,
        date=data.date,
        customer_name=data.customer_name,
        is_company_truck_required=data.is_company_truck_required,
        materials_needed=data.materials_needed,
        special_tools_needed=data.special_tools_needed,
        existing_damage_notes=data.existing_damage_notes,
        flooring_protection_needed=data.flooring_protection_needed,
        dump_run_required=data.dump_run_required,
        customer_keeping_materials=data.customer_keeping_materials,
        materials_to_return=data.materials_to_return,
        inventory_used=data.inventory_used,
        pickup_required=data.pickup_required,
        damages_or_quality_concerns=data.damages_or_quality_concerns,
        scope_change_notes=data.scope_change_notes,
    )

    session.add(inspection)
    session.commit()
    session.refresh(inspection)

    # Reload with relationships
    statement = (
        select(JobInspection)
        .where(JobInspection.id == inspection.id)
        .options(
            selectinload(JobInspection.job).selectinload(Job.client),
            selectinload(JobInspection.photos),
        )
    )
    inspection = session.exec(statement).first()

    return inspection_to_response(inspection)


@router.get("/{inspection_id}", response_model=InspectionResponse)
def get_inspection(
    inspection_id: int,
    session: DBSession,
    current_user: CurrentUser,
):
    """Get a specific inspection"""
    statement = (
        select(JobInspection)
        .where(JobInspection.id == inspection_id)
        .options(
            selectinload(JobInspection.job).selectinload(Job.client),
            selectinload(JobInspection.job).selectinload(Job.assigned_workers),
            selectinload(JobInspection.photos),
        )
    )
    inspection = session.exec(statement).first()

    if not inspection:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Inspection not found",
        )

    _require_job_access(session, inspection.job, current_user)

    return inspection_to_response(inspection)


@router.put("/{inspection_id}", response_model=InspectionResponse)
def update_inspection(
    inspection_id: int,
    data: InspectionUpdate,
    session: DBSession,
    current_user: CurrentUser,
):
    """Update an inspection"""
    statement = (
        select(JobInspection)
        .where(JobInspection.id == inspection_id)
        .options(
            selectinload(JobInspection.job).selectinload(Job.assigned_workers),
        )
    )
    inspection = session.exec(statement).first()

    if not inspection:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Inspection not found",
        )

    _require_job_access(session, inspection.job, current_user)

    # Update fields
    update_data = data.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(inspection, key, value)

    session.add(inspection)
    session.commit()

    # Reload with relationships
    statement = (
        select(JobInspection)
        .where(JobInspection.id == inspection_id)
        .options(
            selectinload(JobInspection.job).selectinload(Job.client),
            selectinload(JobInspection.photos),
        )
    )
    inspection = session.exec(statement).first()

    return inspection_to_response(inspection)


def _get_inspection_with_workers(session, inspection_id: int) -> JobInspection:
    inspection = session.exec(
        select(JobInspection)
        .where(JobInspection.id == inspection_id)
        .options(selectinload(JobInspection.job).selectinload(Job.assigned_workers))
    ).first()
    if not inspection:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Inspection not found",
        )
    return inspection


def _get_photo_with_access(session, photo_id: int, current_user: User) -> InspectionPhoto:
    photo = session.get(InspectionPhoto, photo_id)
    if not photo:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Photo not found",
        )
    inspection = _get_inspection_with_workers(session, photo.inspection_id)
    _require_job_access(session, inspection.job, current_user)
    return photo


def _validate_photo(file: UploadFile) -> None:
    validate_image_file(file)
    validate_file_size(file)
    if not file.content_type or not file.content_type.startswith("image/"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File '{file.filename}' is not an image",
        )


def _delete_photo_file(public_url: str) -> None:
    try:
        delete_file_from_s3(public_url)
    except Exception as exc:
        logger.warning("Failed to delete S3 object %s: %s", public_url, exc)


@router.post("/{inspection_id}/photos", response_model=list[InspectionPhotoResponse])
def upload_inspection_photos(
    inspection_id: int,
    session: DBSession,
    current_user: CurrentUser,
    files: list[UploadFile] = File(...),
):
    """Upload photos to an inspection (manager, or a worker assigned to the job)"""
    inspection = _get_inspection_with_workers(session, inspection_id)
    _require_job_access(session, inspection.job, current_user)

    for file in files:
        _validate_photo(file)

    photos = []
    for file in files:
        public_url = upload_file_to_s3(
            file_bytes=file.file.read(),
            filename=os.path.basename(file.filename or "photo.jpg"),
            content_type=file.content_type,
            company_id=current_user.company_id,
            prefix=f"inspections/{inspection.job_id}/{inspection.type}",
        )
        photo = InspectionPhoto(inspection_id=inspection_id, public_url=public_url)
        session.add(photo)
        photos.append(photo)

    session.commit()
    for photo in photos:
        session.refresh(photo)

    return [photo_to_response(photo) for photo in photos]


@router.put("/photos/{photo_id}", response_model=InspectionPhotoResponse)
def update_inspection_photo(
    photo_id: int,
    session: DBSession,
    current_user: CurrentUser,
    caption: str = Body(None, embed=True),
):
    """Update an inspection photo caption"""
    photo = _get_photo_with_access(session, photo_id, current_user)

    if caption is not None:
        photo.caption = caption

    session.add(photo)
    session.commit()
    session.refresh(photo)

    return photo_to_response(photo)


@router.delete("/photos/{photo_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_inspection_photo(
    photo_id: int,
    session: DBSession,
    current_user: CurrentUser,
):
    """Delete an inspection photo"""
    photo = _get_photo_with_access(session, photo_id, current_user)

    _delete_photo_file(photo.public_url)

    session.delete(photo)
    session.commit()
